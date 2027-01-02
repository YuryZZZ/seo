#!/usr/bin/env python3
"""
Cloud Run HTTP Microservice for Enterprise Waterfall v2 (`seo-waterfall-v2-runner`).

Zero-external-dependency stdlib HTTP server (listens on $PORT, default 8080)
exposing clean JSON endpoints for `rolewf-langflow`, Cloud Workflows, Cloud Tasks, and CLI:
  - GET  /health
  - GET  /v2/manifest
  - GET  /v2/excel-template
  - GET  /v2/model-leaderboard
  - GET  /v2/column-wiring-audit    (machine-verified v3.0 60-column wiring & hygiene audit)
  - POST /v2/parse-excel-intake
  - POST /v2/optimize-routing
  - POST /v2/run-stage
  - POST /v2/run-pipeline
  - POST /v2/run-excel-batch        (multi-row .xlsx / .csv batch runner -> 63-col export)
  - POST /v2/approve-prompts
  - POST /v2/evolve-skeletons       (Langfuse-driven subject-independent skeleton evolution)
  - POST /v2/scheduled-self-improve (15-min atomic optimizer + weak-column diagnosis + skeleton evolution)
  - POST /v2/validate-media-pack    (multimodal render/SSML/SRT/style-lock validator)
  - POST /v2/compile-render-jobs    (compile Fish Audio TTS + Wan/Qwen image + Wan/HappyHorse video jobs)
  - POST /v2/assemble-deliverable   (compile pipeline output -> 4 publication-ready deliverables)
  - POST /v2/generate-masterpiece   (1-call turnkey: run pipeline + score + assemble + optional GCS upload)
  - POST /v2/jobs/start             (async/sync durable job launcher immune to 600s Cloud Run timeouts)
  - GET  /v2/jobs/status            (live progress & result from memory or GCS checkpoint fallback)
  - POST /v2/jobs/run-wave          (stateless single-stage / bounded-wave runner with GCS checkpoint I/O)
  - GET  /v2/jobs/wave-plan         (deterministic <=180s topological sub-wave execution plan per archetype)
  - GET  /v2/self-improve-ledger    (durable evolution ledger summary + routing override metadata)
  - GET  /v2/provider-circuit-status (live depleted-model TTL circuit-breaker & emergency fallback status)
  - GET  /v2/system-readiness       (unified v4.0 production scorecard across all 28 endpoints)
  - POST /v2/compile-cms-pack       (compile draft-safe WordPress, Webflow, Shopify OS 2.0, Next.js payloads)
  - POST /v2/build-interlinking-graph (build connected cross-row hub-and-spoke interlinking graph from batch)
  - POST /v2/compile-site-cluster   (compile hub-and-spoke graph + sitemap.xml + 2026 GEO llms.txt + link patches)
  - POST /v2/compile-release-bundle (turnkey release bundle: robots.txt + sitemap.xml + llms.txt + link graph)
"""

from __future__ import annotations

import argparse
import copy
import html as html_lib
import importlib.util
import inspect
import ipaddress
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import nullcontext
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_sibling(module_name: str, filename: str) -> Any:
    path = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


STAGE_RUNNER = _load_sibling("wf2_stage_runner", "run_enterprise_waterfall_7stage.py")
APPROVAL_RUNNER = _load_sibling("wf2_approval_runner", "run_5agent_prompt_approval.py")
LANGFUSE_MOD = _load_sibling("wf2_langfuse", "langfuse_client_v2.py")
MASTERPIECE_MOD = _load_sibling("wf2_masterpiece", "masterpiece_scorer.py")
ASSEMBLE_MOD = _load_sibling("wf2_assemble", "assemble_masterpiece_deliverable.py")
OPTIMIZER_MOD = _load_sibling("wf2_optimizer", "langfuse_model_optimizer.py")

_OPTIONAL_SIBLING_CACHE: dict[str, tuple[int, Any]] = {}


def _try_load_sibling(module_name: str, filename: str) -> Any | None:
    """Lazily load an optional sibling module at request time (auto-reloads on mtime change)."""
    path = SCRIPT_DIR / filename
    if not path.exists():
        return None
    mtime_ns = path.stat().st_mtime_ns
    cached = _OPTIONAL_SIBLING_CACHE.get(module_name)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    _OPTIONAL_SIBLING_CACHE[module_name] = (mtime_ns, mod)
    return mod


_DYNAMIC_SLOT_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.\-]+)\s*\}\}")
_ROW_REF_RE = re.compile(r"\{\{\s*row\.([A-Za-z0-9\-]+)\.([A-Za-z0-9_.]+)\s*\}\}")
_RAW_INTAKE_SKELETON_KEYS: frozenset[str] = frozenset(
    {
        "excel_base_brief",
        "overall_site_description",
        "content_type_profile",
        "main_keyword",
        "page_topics_and_outcome",
        "target_market_or_location",
    }
)
_FULL_SKELETON_KEYS: frozenset[str] = _RAW_INTAKE_SKELETON_KEYS | {"llm_adapted_site_dna"}
_WAVE0_INTAKE_SLOTS: frozenset[str] = frozenset(
    {
        "excel_base_brief",
        "overall_site_description",
        "content_type_profile",
        "keyword",
        "page_topics_and_outcome",
        "location",
        "site_base_url",
        "analysis_date",
    }
)
_VALID_CAPABILITY_TIERS: frozenset[str] = frozenset(
    {
        "reasoning_tier",
        "writer_tier",
        "extractor_tier",
        "judge_tier",
        "deterministic_tool_tier",
    }
)
_VALID_RENDER_TIERS: frozenset[str] = frozenset({"image_render_tier", "video_render_tier", "tts_tier"})
_FORBIDDEN_CONCRETE_MODEL_KEYS: frozenset[str] = frozenset(
    {"model_id", "primary_model", "fallback_model", "synthesis_model", "render_model"}
)
_CONCRETE_VENDOR_MODEL_RE = re.compile(
    r"\b(?:claude-[a-z0-9.\-]+|elevenlabs[a-z0-9.\-_]*|gpt-[0-9][a-z0-9.\-]*|glm-[0-9][a-z0-9.\-]*|"
    r"dola-seed-[a-z0-9.\-]+|wan[0-9]\.[0-9]-[a-z0-9.\-]+|happyhorse-[0-9][a-z0-9.\-]*|"
    r"qwen-(?:image|audio)-[a-z0-9.\-]+|qwen3-tts-[a-z0-9.\-]+|z-image-[a-z0-9.\-]+)\b",
    re.IGNORECASE,
)
_LOCAL_SERVICE_BIAS_RE = re.compile(
    r"\b(?:hvac|plumber|plumbing|roofing|electrician|service_area_section|local_service_page|"
    r"commercial\s+hvac|austin,\s*tx)\b",
    re.IGNORECASE,
)
_REQUIRED_DETERMINISTIC_L6_IDS: frozenset[str] = frozenset({"L6-901", "L6-902", "L6-903", "L6-502", "L6-515"})


def _resolve_external_tier_cfg(fdef: dict[str, Any], routing: dict[str, Any]) -> dict[str, Any]:
    """Resolve concrete runtime model/render config strictly from external model_routing_config_v2.json."""
    ec = fdef.get("execution_config") or {}
    tiers = routing.get("tiers") or {}
    tier_aliases = routing.get("tier_aliases") or {}
    raw_tier = ec.get("capability_tier") or ec.get("model_alias") or "extractor_tier"
    tier_name = tier_aliases.get(raw_tier, raw_tier)
    tier_cfg = dict(tiers.get(tier_name) or (routing.get("aliases") or {}).get(raw_tier) or {})
    render_tier = ec.get("render_tier")
    render_cfg = dict(tiers.get(render_tier) or {}) if render_tier else {}
    return {
        "capability_tier": tier_name,
        "render_tier": render_tier,
        "primary_model": tier_cfg.get("primary"),
        "fallback_model": tier_cfg.get("fallback"),
        "temperature": ec.get("temperature") if ec.get("temperature") is not None else tier_cfg.get("temperature"),
        "thinking": ec.get("thinking") if isinstance(ec.get("thinking"), dict) else tier_cfg.get("thinking"),
        "render_model": render_cfg.get("render_model") or render_cfg.get("render_primary") or render_cfg.get("primary"),
        "fallback_render_model": (
            render_cfg.get("fallback_render_model") or render_cfg.get("render_fallback") or render_cfg.get("fallback")
        ),
    }


def _strict_ltr_dependency_violations(fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return dependency edges that point rightward by actual active-column order.

    The audit used to compare only waterfall stage levels, which missed a
    same-stage dependency on a later column (for example L6-502 -> L6-901).
    Execution still topo-sorts within a stage, but the published strict
    left-to-right guarantee is about actual column order, so this helper is the
    single source of truth for that check.
    """
    index = {f["field_id"]: i for i, f in enumerate(fields)}
    level = {f["field_id"]: int(f.get("waterfall_level", 0)) for f in fields}
    violations: list[dict[str, Any]] = []
    for f in fields:
        fid = f["field_id"]
        for dep in f.get("depends_on") or []:
            if dep not in index:
                continue
            if index[dep] > index[fid]:
                violations.append(
                    {
                        "field_id": fid,
                        "depends_on": dep,
                        "column_index": index[fid],
                        "dependency_column_index": index[dep],
                        "stage_level": level[fid],
                        "dependency_stage_level": level[dep],
                        "same_stage": level[dep] == level[fid],
                    }
                )
    return violations


def _audit_column_wiring(
    *,
    include_columns: bool = True,
    stage_level: int | None = None,
    content_type: str | None = None,
) -> dict[str, Any]:
    """Programmatically verify v3.0 60-column wiring, tier decoupling, DAG hygiene, and deterministic L6 nodes."""
    bundle = STAGE_RUNNER.load_enterprise_bundle()
    routing = bundle["routing"]
    all_fields = bundle["fields"]
    all_active = [f for f in all_fields if f.get("is_active", True)]
    retired_fields = [f for f in all_fields if not f.get("is_active", True)]
    if content_type:
        active_fields = [f for f in all_active if content_type in (f.get("content_types") or [])]
    else:
        active_fields = all_active

    col_index = {f["field_id"]: idx for idx, f in enumerate(all_active)}
    col_level = {f["field_id"]: int(f.get("waterfall_level", 0)) for f in all_active}
    id_to_name = {f["field_id"]: f.get("field_name", "") for f in all_active}
    l1_905_idx = col_index.get("L1-905", -1)
    ltr_violations = _strict_ltr_dependency_violations(all_active)

    # Verify full DAG acyclicity via Kahn's topological sort
    indeg: dict[str, int] = {f["field_id"]: 0 for f in all_active}
    children: dict[str, list[str]] = {f["field_id"]: [] for f in all_active}
    for f in all_active:
        fid_k = f["field_id"]
        for d in f.get("depends_on") or []:
            if d in indeg:
                indeg[fid_k] += 1
                children[d].append(fid_k)
    q = [k for k, v in indeg.items() if v == 0]
    visited_dag = 0
    while q:
        cur = q.pop(0)
        visited_dag += 1
        for nxt in children[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    dag_acyclic = visited_dag == len(all_active)

    stage_counts: dict[str, int] = {}
    columns_out: list[dict[str, Any]] = []
    defects: list[dict[str, Any]] = []

    llm_ok = 0
    fb_ok = 0
    temp_think_ok = 0
    council_render_ok = 0
    council_always_enabled_count = 0
    escalation_only_count = 0
    escalation_eligible_count = 0
    multimodal_render_count = 0
    deterministic_tool_count = 0
    deterministic_l6_ids_found: list[str] = []
    langfuse_ok = 0
    skeleton_ok = 0
    prompt_slot_ok = 0
    deps_total = 0
    deps_wired_ok = 0
    ltr_order_ok = len(ltr_violations) == 0
    hardcoded_model_violations: list[dict[str, Any]] = []
    self_ref_l1_violations: list[dict[str, Any]] = []
    undeclared_prompt_deps: list[dict[str, Any]] = []
    local_service_bias_hits: list[dict[str, Any]] = []
    verified_columns = 0

    for fdef in active_fields:
        fid = fdef["field_id"]
        lvl = int(fdef.get("waterfall_level", 0))
        lvl_key = f"L{lvl}"
        stage_counts[lvl_key] = stage_counts.get(lvl_key, 0) + 1

        ec = fdef.get("execution_config") or {}
        resolved = _resolve_external_tier_cfg(fdef, routing)
        si = fdef.get("system_instruction") or {}
        dp = str(fdef.get("dynamic_prompt") or "")

        capability_tier = ec.get("capability_tier")
        render_tier = ec.get("render_tier")
        primary_model = resolved.get("primary_model")
        fallback_model = resolved.get("fallback_model")
        temperature = resolved.get("temperature")
        thinking = resolved.get("thinking")
        council = ec.get("council_deliberation") if isinstance(ec.get("council_deliberation"), dict) else None
        render_model = resolved.get("render_model")
        fallback_render_model = resolved.get("fallback_render_model")
        lf = ec.get("langfuse") if isinstance(ec.get("langfuse"), dict) else {}
        dcs = si.get("dynamic_context_skeleton")
        field_mode = str(fdef.get("field_mode") or "")

        col_defects: list[str] = []

        # 1. Abstract capability_tier & zero hardcoded concrete model IDs inside column spec
        bad_ec_keys = sorted(k for k in _FORBIDDEN_CONCRETE_MODEL_KEYS if k in ec)
        col_json_str = json.dumps(fdef, ensure_ascii=False)
        vendor_hits = sorted(set(_CONCRETE_VENDOR_MODEL_RE.findall(col_json_str)))
        if bad_ec_keys or vendor_hits:
            hardcoded_model_violations.append({"field_id": fid, "bad_keys": bad_ec_keys, "vendor_hits": vendor_hits})
            col_defects.append(f"hardcoded_model_id_in_column:keys={bad_ec_keys},vendors={vendor_hits}")

        has_valid_tier = capability_tier in _VALID_CAPABILITY_TIERS and (
            render_tier is None or render_tier in _VALID_RENDER_TIERS
        )
        has_llm = bool(has_valid_tier and primary_model)
        if has_llm:
            llm_ok += 1
        else:
            col_defects.append("missing_or_invalid_capability_tier_or_runtime_resolution")

        has_fb = bool(fallback_model)
        if has_fb:
            fb_ok += 1
        else:
            col_defects.append("missing_external_fallback_model")

        has_tt = (temperature is not None) and isinstance(thinking, dict)
        if has_tt:
            temp_think_ok += 1
        else:
            col_defects.append("missing_temperature_or_thinking")

        # 2. Escalation-only councils & render tiers
        has_cr = isinstance(council, dict) or bool(render_tier)
        if has_cr:
            council_render_ok += 1
        else:
            col_defects.append("missing_council_or_render_config")
        if isinstance(council, dict):
            if council.get("enabled") is True:
                council_always_enabled_count += 1
                col_defects.append("council_always_enabled_must_be_escalation_only")
            if council.get("enabled") is False and council.get("trigger_mode") == "escalation_only":
                escalation_only_count += 1
            if council.get("escalation_eligible") is True:
                escalation_eligible_count += 1
        if render_tier:
            multimodal_render_count += 1

        # 3. Deterministic tool node check
        if field_mode == "deterministic_tool" or capability_tier == "deterministic_tool_tier":
            deterministic_tool_count += 1
            if lvl == 6 and field_mode == "deterministic_tool" and capability_tier == "deterministic_tool_tier":
                deterministic_l6_ids_found.append(fid)

        # 4. Langfuse enabled
        has_lf = lf.get("enabled") is True
        if has_lf:
            langfuse_ok += 1
        else:
            col_defects.append("langfuse_not_enabled")

        # 5. Dynamic context skeleton & zero self-referential L1 slots
        c_idx = col_index.get(fid, 9999)
        if fid == "L1-000":
            has_skel = isinstance(dcs, dict) and set(dcs.keys()) == {"excel_base_brief"}
            if isinstance(dcs, dict) and (
                "llm_adapted_site_dna" in dcs
                or "dynamic_site_dna_and_prompt_adapter" in json.dumps(dcs)
                or len(dcs) != 1
            ):
                self_ref_l1_violations.append({"field_id": fid, "keys": sorted(dcs.keys())})
                col_defects.append("self_referential_l1_000_skeleton")
        elif l1_905_idx >= 0 and c_idx <= l1_905_idx:
            has_skel = isinstance(dcs, dict) and _RAW_INTAKE_SKELETON_KEYS.issubset(dcs.keys()) and (
                "llm_adapted_site_dna" not in dcs
            )
            if isinstance(dcs, dict) and (
                "llm_adapted_site_dna" in dcs or "dynamic_site_dna_and_prompt_adapter" in json.dumps(dcs)
            ):
                self_ref_l1_violations.append({"field_id": fid, "keys": sorted(dcs.keys())})
                col_defects.append("self_referential_l1_site_dna_slot")
        else:
            has_skel = (
                isinstance(dcs, dict)
                and _FULL_SKELETON_KEYS.issubset(dcs.keys())
                and dcs.get("llm_adapted_site_dna") == "{{row.L1-905.dynamic_site_dna_and_prompt_adapter}}"
            )
        if has_skel:
            skeleton_ok += 1
        else:
            col_defects.append("invalid_system_instruction_dynamic_context_skeleton")

        # 6. Dynamic prompt slots & zero undeclared prompt dependencies
        slots = _DYNAMIC_SLOT_RE.findall(dp)
        has_slots = len(slots) > 0
        if has_slots:
            prompt_slot_ok += 1
        else:
            col_defects.append("missing_dynamic_prompt_slots")

        deps = list(fdef.get("depends_on") or [])
        dep_names = {id_to_name.get(d, "") for d in deps}
        bad_slots: list[str] = []
        for raw_slot in slots:
            if raw_slot in _WAVE0_INTAKE_SLOTS:
                continue
            if raw_slot.startswith("row."):
                parts = raw_slot.split(".")
                if len(parts) >= 2 and parts[1] in deps:
                    continue
                bad_slots.append(raw_slot)
            elif raw_slot in dep_names:
                continue
            else:
                bad_slots.append(raw_slot)
        if bad_slots:
            undeclared_prompt_deps.append({"field_id": fid, "undeclared_slots": sorted(set(bad_slots))})
            col_defects.append(f"undeclared_prompt_deps:{sorted(set(bad_slots))}")

        row_refs = [f"{{{{row.{m[0]}.{m[1]}}}}}" for m in _ROW_REF_RE.findall(dp)]
        ref_ids = {m[0] for m in _ROW_REF_RE.findall(dp)}
        missing_deps = [d for d in deps if d not in ref_ids]
        forward_stage_deps = [d for d in deps if d not in col_level or col_level[d] > lvl]
        if forward_stage_deps:
            ltr_order_ok = False
            col_defects.append(f"forward_stage_deps:{forward_stage_deps}")
        rightward_column_deps = [d for d in deps if d in col_index and col_index[d] > c_idx]
        if rightward_column_deps:
            ltr_order_ok = False
            col_defects.append(f"rightward_column_deps:{rightward_column_deps}")
        if deps:
            deps_total += 1
            if not missing_deps and not forward_stage_deps and not rightward_column_deps:
                deps_wired_ok += 1
            elif missing_deps:
                col_defects.append(f"missing_row_ref_tokens:{missing_deps}")

        # 7. Zero local-service bias
        bias_matches = sorted(set(_LOCAL_SERVICE_BIAS_RE.findall(col_json_str)))
        if bias_matches:
            local_service_bias_hits.append({"field_id": fid, "matches": bias_matches})
            col_defects.append(f"local_service_bias:{bias_matches}")

        col_passed = len(col_defects) == 0
        if col_passed:
            verified_columns += 1
        else:
            defects.append({"field_id": fid, "field_name": fdef.get("field_name"), "issues": col_defects})

        if include_columns and (stage_level is None or lvl == stage_level):
            columns_out.append(
                {
                    "field_id": fid,
                    "field_name": fdef.get("field_name"),
                    "waterfall_level": lvl,
                    "section": fdef.get("section"),
                    "field_mode": field_mode,
                    "capability_tier": capability_tier,
                    "render_tier": render_tier,
                    "resolved_runtime_model": primary_model,
                    "resolved_fallback_model": fallback_model,
                    "temperature": temperature,
                    "thinking": thinking,
                    "council_deliberation": council,
                    "resolved_render_model": render_model,
                    "resolved_fallback_render_model": fallback_render_model,
                    "langfuse_enabled": has_lf,
                    "langfuse_trace_name": lf.get("trace_name"),
                    "skeleton_version": si.get("skeleton_version"),
                    "has_dynamic_context_skeleton": has_skel,
                    "dynamic_prompt_slot_count": len(slots),
                    "depends_on_count": len(deps),
                    "row_ref_tokens": row_refs,
                    "all_deps_wired_left_to_right": (
                        not missing_deps and not forward_stage_deps and not rightward_column_deps
                    ),
                    "passed": col_passed,
                }
            )

    # Template-level local-service bias check & external routing Fish Audio / zero-ElevenLabs check
    tpl_bias = sorted(set(_LOCAL_SERVICE_BIAS_RE.findall(json.dumps(bundle.get("templates") or {}, ensure_ascii=False))))
    if tpl_bias:
        local_service_bias_hits.append({"scope": "content_type_templates_v2.json", "matches": tpl_bias})

    routing_str = json.dumps(routing, ensure_ascii=False).lower()
    tts_tier_cfg = (routing.get("tiers") or {}).get("tts_tier") or {}
    tts_primary = str(tts_tier_cfg.get("render_model") or tts_tier_cfg.get("render_primary") or "")
    tts_fallback = str(tts_tier_cfg.get("fallback_render_model") or tts_tier_cfg.get("render_fallback") or "")
    fish_audio_ok = (
        ("s2.1-pro" in tts_primary)
        and ("drama-3" in tts_fallback)
        and ("elevenlabs" not in routing_str)
        and ("claude-" not in routing_str)
    )
    missing_det_l6 = sorted(_REQUIRED_DETERMINISTIC_L6_IDS - set(deterministic_l6_ids_found)) if not content_type else []
    det_l6_ok = len(missing_det_l6) == 0

    total = len(active_fields)
    optional_modules = {
        "excel_batch_runner": _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py") is not None,
        "dynamic_prompt_evolver": _try_load_sibling("wf2_prompt_evolver", "dynamic_prompt_evolver.py") is not None,
        "multimodal_production_validator": _try_load_sibling(
            "wf2_multimodal_validator", "multimodal_production_validator.py"
        )
        is not None,
        "skeleton_playbook_loader": _try_load_sibling(
            "wf2_skeleton_playbooks", "skeleton_playbook_loader.py"
        )
        is not None,
        "fish_audio_pack_compiler": _try_load_sibling(
            "wf2_fish_audio_compiler", "fish_audio_pack_compiler.py"
        )
        is not None,
    }
    audit_passed = (
        verified_columns == total
        and total > 0
        and ltr_order_ok
        and dag_acyclic
        and len(hardcoded_model_violations) == 0
        and len(local_service_bias_hits) == 0
        and len(self_ref_l1_violations) == 0
        and len(undeclared_prompt_deps) == 0
        and det_l6_ok
        and fish_audio_ok
        and council_always_enabled_count == 0
    )
    resp: dict[str, Any] = {
        "status": "ok",
        "architecture_version": routing.get("architecture_version", "3.0"),
        "audit_passed": audit_passed,
        "total_active_columns": total,
        "retired_columns": len(retired_fields),
        "total_fields_including_retired": len(all_fields),
        "verified_columns": verified_columns,
        "verification_ratio": round(verified_columns / total, 4) if total else 0.0,
        "strict_left_to_right_order": ltr_order_ok,
        "strict_left_to_right_violations": ltr_violations,
        "stage_counts": dict(sorted(stage_counts.items())),
        "stage_level_dag_exception": {
            "allowed": True,
            "scope": "same_stage_only",
            "check_basis": "actual_active_column_index",
            "execution_behavior": (
                "Runner topologically sorts declared dependencies within each stage; "
                "strict left-to-right order is enforced against actual active-column order."
            ),
            "documented_in": "docs/tasks/TASK-123-v4817-verification-drift.md",
        },
        "checks": {
            "llm_model_choice": {"passed": llm_ok, "total": total, "all_passed": llm_ok == total},
            "fallback_model": {"passed": fb_ok, "total": total, "all_passed": fb_ok == total},
            "temperature_and_thinking": {
                "passed": temp_think_ok,
                "total": total,
                "all_passed": temp_think_ok == total,
            },
            "council_or_render_config": {
                "passed": council_render_ok,
                "total": total,
                "all_passed": council_render_ok == total,
                "council_always_enabled_columns": council_always_enabled_count,
                "escalation_only_columns": escalation_only_count,
                "escalation_eligible_columns": escalation_eligible_count,
                "multimodal_render_columns": multimodal_render_count,
            },
            "zero_hardcoded_model_ids": {
                "violations": len(hardcoded_model_violations),
                "all_passed": len(hardcoded_model_violations) == 0,
            },
            "zero_local_service_bias": {
                "hits": len(local_service_bias_hits),
                "all_passed": len(local_service_bias_hits) == 0,
            },
            "zero_self_referential_l1_slots": {
                "violations": len(self_ref_l1_violations),
                "all_passed": len(self_ref_l1_violations) == 0,
            },
            "zero_undeclared_prompt_deps": {
                "violations": len(undeclared_prompt_deps),
                "all_passed": len(undeclared_prompt_deps) == 0,
            },
            "deterministic_tool_l6_nodes": {
                "deterministic_tool_columns": deterministic_tool_count,
                "deterministic_l6_nodes": sorted(deterministic_l6_ids_found),
                "missing_required_l6_nodes": missing_det_l6,
                "all_passed": det_l6_ok,
            },
            "strict_left_to_right_order": {
                "violations": ltr_violations,
                "all_passed": ltr_order_ok,
                "checked_by": "actual_active_column_index",
                "stage_level_dag_exception_documented": True,
            },
            "escalation_only_councils": {
                "always_enabled_count": council_always_enabled_count,
                "escalation_only_count": escalation_only_count,
                "escalation_eligible_count": escalation_eligible_count,
                "all_passed": council_always_enabled_count == 0 and escalation_only_count == total,
            },
            "fish_audio_tts_no_elevenlabs": {
                "tts_primary": tts_primary,
                "tts_fallback": tts_fallback,
                "elevenlabs_absent": "elevenlabs" not in routing_str,
                "claude_absent_in_routing": "claude-" not in routing_str,
                "all_passed": fish_audio_ok,
            },
            "langfuse_enabled": {"passed": langfuse_ok, "total": total, "all_passed": langfuse_ok == total},
            "system_instruction_dynamic_skeleton": {
                "passed": skeleton_ok,
                "total": total,
                "all_passed": skeleton_ok == total,
            },
            "dynamic_prompt_slots": {
                "passed": prompt_slot_ok,
                "total": total,
                "all_passed": prompt_slot_ok == total,
            },
            "left_to_right_row_ref_wiring": {
                "passed": deps_wired_ok,
                "total_with_deps": deps_total,
                "all_passed": deps_wired_ok == deps_total,
            },
        },
        "optional_modules_available": optional_modules,
        "defects": defects,
    }
    if include_columns:
        resp["columns"] = columns_out
    return resp

def _default_assets_bucket() -> str:
    proj = (
        os.getenv("GCP_PROJECT")
        or os.getenv("GOOGLE_CLOUD_PROJECT")
        or os.getenv("VERTEX_PROJECT")
        or ""
    ).strip()
    return f"{proj}-seo-waterfall-v2-assets" if proj else "seo-waterfall-v2-assets"


GCS_ASSETS_BUCKET_DEFAULT = _default_assets_bucket()


_JOBS_LOCK = threading.Lock()
_JOBS_STORE: dict[str, dict[str, Any]] = {}
_CHECKPOINT_LOCKS_GUARD = threading.Lock()
_CHECKPOINT_LOCKS: dict[str, threading.Lock] = {}
_APPROVALS_LOCK = threading.Lock()
_HUMAN_REVIEW_APPROVALS: list[dict[str, Any]] = []
_GCS_READ_LOCAL = threading.local()
_LOCAL_STATE_STORE: Any = None
_SAFE_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,127}$")


def _validate_job_id(job_id: str) -> bool:
    if not job_id or ".." in job_id or "/" in job_id or "\\" in job_id:
        return False
    return bool(_SAFE_JOB_ID_RE.fullmatch(job_id))


def _parse_stage_level(raw_stage: Any, *, allow_l_prefix: bool = False) -> int:
    if isinstance(raw_stage, bool):
        raise ValueError(f"stage_level must be an integer between 1 and 7, got {raw_stage!r}")
    if allow_l_prefix and isinstance(raw_stage, str) and raw_stage.strip().upper().startswith("L"):
        stage_level = int(raw_stage.strip()[1:])
    else:
        stage_level = int(raw_stage)
    if not 1 <= stage_level <= 7:
        raise ValueError(f"stage_level must be between 1 and 7, got {stage_level}")
    return stage_level
MAX_REQUEST_BODY_BYTES = int(
    os.getenv("WATERFALL_MAX_REQUEST_BODY_BYTES")
    or os.getenv("MAX_REQUEST_BODY_BYTES")
    or os.getenv("WATERFALL_MAX_REQUEST_BYTES")
    or str(10 * 1024 * 1024)
)
GCSStateError = ASSEMBLE_MOD.GCSStateError
GCSReadError = ASSEMBLE_MOD.GCSReadError
GCSCheckpointError = ASSEMBLE_MOD.GCSCheckpointError
_DISALLOWED_APPROVAL_PRINCIPALS: frozenset[str] = frozenset(
    {"anonymous", "anon", "unknown", "none", "null", "system", "bot", "auto", "self"}
)


def _extract_caller_principal(
    headers: dict[str, str] | None,
    payload: dict[str, Any],
) -> tuple[str, str, str]:
    """Return `(header_principal, auth_source, body_principal)` from request headers and body."""
    hdrs = {str(k).lower(): str(v).strip() for k, v in (headers or {}).items() if v is not None}
    header_principal = ""
    auth_source = "none"
    iap_email = hdrs.get("x-goog-authenticated-user-email", "")
    if iap_email:
        header_principal = iap_email.split(":", 1)[-1].strip() if ":" in iap_email else iap_email
        auth_source = "iap_header"
    elif hdrs.get("x-forwarded-user"):
        header_principal = hdrs["x-forwarded-user"]
        auth_source = "forwarded_user_header"
    elif hdrs.get("x-auth-request-email"):
        header_principal = hdrs["x-auth-request-email"]
        auth_source = "auth_request_email_header"
    elif hdrs.get("x-caller-service"):
        header_principal = hdrs["x-caller-service"]
        auth_source = "caller_service_header"
    body_principal = str(payload.get("principal") or payload.get("actor") or "").strip()
    if not header_principal and body_principal:
        auth_source = "payload_principal"
    return header_principal, auth_source, body_principal


def _is_automation_principal(value: str) -> bool:
    low = str(value or "").strip().lower()
    if not low:
        return False
    if low in _DISALLOWED_APPROVAL_PRINCIPALS:
        return True
    if low.endswith(".gserviceaccount.com") or low.startswith(
        ("serviceaccount:", "svc:", "bot:", "automation:", "ci:", "rolewf-", "cloud-workflows")
    ):
        return True
    self_sa = os.getenv("WATERFALL_SERVICE_ACCOUNT_EMAIL", "").strip().lower()
    return bool(self_sa and low == self_sa)


def _effective_max_request_body_bytes() -> int:
    for env_key in ("WATERFALL_MAX_REQUEST_BODY_BYTES", "MAX_REQUEST_BODY_BYTES", "WATERFALL_MAX_REQUEST_BYTES"):
        raw = os.getenv(env_key, "").strip()
        if raw:
            try:
                val = int(raw)
                if val > 0:
                    return val
            except ValueError:
                pass
    return int(MAX_REQUEST_BODY_BYTES)


def _get_checkpoint_lock(checkpoint_uri: str) -> threading.Lock:
    with _CHECKPOINT_LOCKS_GUARD:
        lock = _CHECKPOINT_LOCKS.get(checkpoint_uri)
        if lock is None:
            lock = threading.Lock()
            _CHECKPOINT_LOCKS[checkpoint_uri] = lock
        return lock


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _gcs_bucket(payload: dict[str, Any] | None = None) -> str:
    p = payload or {}
    return str(
        p.get("gcs_bucket")
        or os.getenv("SEO_WATERFALL_STATE_GCS_BUCKET")
        or os.getenv("GCS_ASSETS_BUCKET")
        or _default_assets_bucket()
    )


def _parse_gs_uri(gs_uri: str) -> tuple[str, str] | None:
    s = str(gs_uri or "").strip()
    if not s.startswith("gs://"):
        return None
    rest = s[5:]
    if "/" not in rest:
        return None
    bucket, obj = rest.split("/", 1)
    if not bucket or not obj:
        return None
    return bucket, obj


def _call_upload_bytes_to_gcs(
    items: list[tuple[str, bytes, str]],
    *,
    bucket_name: str,
    prefix: str,
    if_generation_match: int | str | None = None,
) -> dict[str, Any]:
    upload_fn = ASSEMBLE_MOD.upload_bytes_to_gcs
    if if_generation_match is not None:
        try:
            return upload_fn(
                items,
                bucket_name=bucket_name,
                prefix=prefix,
                if_generation_match=if_generation_match,
            )
        except TypeError as exc:
            if "if_generation_match" not in str(exc):
                raise
    return upload_fn(items, bucket_name=bucket_name, prefix=prefix)


def _write_json_to_gcs(
    bucket: str,
    obj_name: str,
    data: dict[str, Any] | list[Any],
    *,
    if_generation_match: int | str | None = None,
) -> dict[str, Any]:
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return _call_upload_bytes_to_gcs(
        [(obj_name, raw, "application/json; charset=utf-8")],
        bucket_name=bucket,
        prefix="",
        if_generation_match=if_generation_match,
    )


def _read_json_from_gcs(bucket: str, obj_name: str, timeout: float = 5.0) -> Any | None:
    meta: dict[str, Any] = {}
    try:
        parsed = ASSEMBLE_MOD.read_json_from_gcs(bucket, obj_name, timeout=timeout, meta_out=meta)
    finally:
        _GCS_READ_LOCAL.last_meta = meta
    return parsed


def _read_json_from_gcs_with_generation(
    bucket: str, obj_name: str, timeout: float = 5.0
) -> tuple[Any | None, int | None]:
    meta: dict[str, Any] = {}
    try:
        parsed = ASSEMBLE_MOD.read_json_from_gcs(bucket, obj_name, timeout=timeout, meta_out=meta)
    finally:
        _GCS_READ_LOCAL.last_meta = meta
    gen = meta.get("generation")
    if parsed is None and gen is None:
        gen = 0
    return parsed, gen


def _has_optional_optimizer_gcs_token() -> str | None:
    token_fn = getattr(OPTIMIZER_MOD, "_fetch_gcs_access_token", None)
    if callable(token_fn):
        try:
            tok = token_fn(timeout_s=2.0)
            return str(tok).strip() if tok else None
        except Exception:
            return None
    return None


def _persist_job_record(record: dict[str, Any], persist_gcs: bool = False) -> None:
    job_id = str(record["job_id"])
    with _JOBS_LOCK:
        _JOBS_STORE[job_id] = dict(record)
    if persist_gcs or os.getenv("K_SERVICE"):
        bucket = str(record.get("gcs_bucket") or _gcs_bucket())
        obj_name = f"v3-jobs/{job_id}.json"
        try:
            _write_json_to_gcs(bucket, obj_name, record)
        except Exception:
            pass


def _build_server_wave_plan(
    archetype_id: str,
    max_llm_cols_per_wave: int = 4,
    *,
    defer_media: bool = False,
    media_only: bool = False,
    fill_all_columns: bool = False,
) -> list[dict[str, Any]]:
    """Build a deterministic topological sub-wave plan (<=max_llm_cols_per_wave LLM cols per wave)."""
    excel_mod = _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py")
    if excel_mod is not None and hasattr(excel_mod, "build_timeout_safe_wave_plan"):
        wp_kwargs: dict[str, Any] = {
            "max_llm_cols_per_wave": max_llm_cols_per_wave,
            "defer_media": defer_media,
            "media_only": media_only,
        }
        try:
            if "fill_all_columns" in inspect.signature(excel_mod.build_timeout_safe_wave_plan).parameters:
                wp_kwargs["fill_all_columns"] = bool(fill_all_columns)
        except (TypeError, ValueError):
            pass
        return excel_mod.build_timeout_safe_wave_plan(archetype_id, **wp_kwargs)

    bundle = STAGE_RUNNER.load_enterprise_bundle()
    tpl = (bundle.get("templates") or {}).get(archetype_id)
    if not tpl:
        raise ValueError(f"Unknown archetype_id: {archetype_id!r}")
    allowed_ids = set(tpl.get("default_field_ids") or tpl.get("field_ids") or [])
    active = [f for f in bundle["fields"] if f.get("is_active", True) and f["field_id"] in allowed_ids]
    by_stage: dict[int, list[dict[str, Any]]] = {}
    for f in active:
        by_stage.setdefault(int(f.get("waterfall_level", 1)), []).append(f)

    waves: list[dict[str, Any]] = []
    done_ids: set[str] = set()
    w_idx = 1
    for lvl in sorted(by_stage):
        pending = list(by_stage[lvl])
        while pending:
            ready = [
                f for f in pending if all((d not in allowed_ids or d in done_ids) for d in (f.get("depends_on") or []))
            ]
            if not ready:
                ready = [pending[0]]
            det_ready = [
                f
                for f in ready
                if f.get("field_mode") == "deterministic_tool"
                or (f.get("execution_config") or {}).get("capability_tier") == "deterministic_tool_tier"
            ]
            llm_ready = [f for f in ready if f not in det_ready]
            if det_ready:
                chunk = det_ready
                is_det = True
            else:
                chunk = llm_ready[: max(1, int(max_llm_cols_per_wave))]
                is_det = False
            fids = [f["field_id"] for f in chunk]
            waves.append(
                {
                    "wave_index": w_idx,
                    "wave_id": f"L{lvl}-W{w_idx:02d}",
                    "stage_level": lvl,
                    "field_ids": fids,
                    "column_count": len(fids),
                    "is_deterministic_only": is_det,
                    "estimated_max_seconds": 5 if is_det else min(180, len(fids) * 40),
                }
            )
            done_ids.update(fids)
            picked = set(fids)
            pending = [f for f in pending if f["field_id"] not in picked]
            w_idx += 1
    return waves


def _load_job_record(job_id: str, bucket_override: str | None = None) -> dict[str, Any] | None:
    with _JOBS_LOCK:
        if job_id in _JOBS_STORE:
            return dict(_JOBS_STORE[job_id])
    bucket = bucket_override or _gcs_bucket()
    try:
        loaded = _read_json_from_gcs(bucket, f"v3-jobs/{job_id}.json")
    except GCSReadError as exc:
        if not os.getenv("K_SERVICE") and not os.getenv("GCP_ACCESS_TOKEN") and "auth/token" in str(exc).lower():
            return None
        raise
    if isinstance(loaded, dict) and loaded.get("job_id"):
        with _JOBS_LOCK:
            _JOBS_STORE[job_id] = dict(loaded)
        return loaded
    return None


def _execute_async_job(job_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    mode = str(payload.get("mode") or "masterpiece").strip().lower()
    dry_run = bool(payload.get("dry_run", True))
    upload_gcs = bool(payload.get("upload_gcs", False))
    persist_gcs = bool(
        payload.get(
            "persist_gcs",
            upload_gcs or bool(os.getenv("K_SERVICE")) or (_LOCAL_STATE_STORE is not None),
        )
    )
    bucket = _gcs_bucket(payload)
    start_stage = int(payload.get("start_stage", 1))
    end_stage = int(payload.get("end_stage", 7))

    rec = _load_job_record(job_id, bucket) or {"job_id": job_id}
    rec.update({"status": "RUNNING", "started_at": _utc_now_iso(), "updated_at": _utc_now_iso(), "gcs_bucket": bucket})
    _persist_job_record(rec, persist_gcs=persist_gcs)

    try:
        if mode == "excel_batch":
            mod = _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py")
            if mod is None:
                raise RuntimeError("excel_batch_runner.py is not available")
            batch_kwargs: dict[str, Any] = {
                "csv_text": payload.get("csv_text"),
                "xlsx_base64": payload.get("xlsx_base64"),
                "rows": payload.get("rows"),
                "dry_run": dry_run,
                "start_stage": start_stage,
                "end_stage": end_stage,
                "max_rows": int(payload.get("max_rows", 25)),
            }
            sig = inspect.signature(mod.run_excel_batch)
            for opt in (
                "compile_deliverables_per_row",
                "site_base_url",
                "upload_gcs",
                "gcs_bucket",
                "gcs_prefix",
                "defer_media",
                "media_only",
            ):
                if opt in payload and opt in sig.parameters:
                    batch_kwargs[opt] = payload[opt]
            batch_res = mod.run_excel_batch(**batch_kwargs)
            rec.update(
                {
                    "status": "SUCCEEDED" if batch_res.get("status") in ("PASS", "PARTIAL") else "FAILED",
                    "completed_stages": list(range(start_stage, end_stage + 1)),
                    "result": batch_res,
                    "completed_at": _utc_now_iso(),
                    "updated_at": _utc_now_iso(),
                }
            )
            _persist_job_record(rec, persist_gcs=persist_gcs)
            return rec

        # Default mode == "masterpiece": execute stage-by-stage with checkpoints
        defer_media = bool(payload.get("defer_media", False))
        media_only = bool(payload.get("media_only", False))
        if defer_media and media_only:
            raise ValueError("defer_media and media_only cannot both be True.")
        intake = _intake(payload)
        content_type = intake["content_type"]
        waves_for_count = _build_server_wave_plan(
            content_type,
            max_llm_cols_per_wave=4,
            defer_media=defer_media,
            media_only=media_only,
        )
        total_cols = sum(int(w.get("column_count", len(w.get("field_ids", [])))) for w in waves_for_count)
        state = payload.get("state") or STAGE_RUNNER.init_pipeline_state(
            content_type=content_type,
            keyword=intake["keyword"],
            location=intake["location"],
            analysis_date=str(payload.get("analysis_date") or date.today().isoformat()),
            topic=intake["topic"],
            desired_outcome=intake["desired_outcome"],
            source_text=intake["source_text"],
            site_description=intake["site_description"],
            excel_base_brief=intake.get("excel_base_brief"),
            initial_inputs=intake.get("initial_inputs"),
        )
        if isinstance(payload.get("prior_fields"), dict) and payload["prior_fields"]:
            state.setdefault("fields", {}).update(payload["prior_fields"])
        state["defer_media"] = defer_media
        state["media_only"] = media_only
        state["media_status"] = (
            "DEFERRED_TO_LATER_STAGE"
            if defer_media
            else ("MEDIA_ONLY_RENDER_PASS" if media_only else "INLINE_WITH_PIPELINE")
        )
        rec["defer_media"] = defer_media
        rec["media_only"] = media_only
        rec["media_status"] = state["media_status"]
        rec["total_columns"] = total_cols
        rec["completed_stages"] = []
        rec["completed_columns"] = 0
        _persist_job_record(rec, persist_gcs=persist_gcs)

        stages_to_run = [5] if media_only else [
            lvl for lvl in range(start_stage, end_stage + 1) if not (defer_media and lvl == 5)
        ]
        halted_hard_fail = False
        for lvl in stages_to_run:
            stage_res = STAGE_RUNNER.run_stage(
                lvl,
                state,
                content_type=content_type,
                dry_run=dry_run,
                use_batching=intake["use_batching"],
                batch_size=intake["batch_size"],
                use_council_deliberation=intake["use_council_deliberation"],
                use_adaptive_routing=intake["use_adaptive_routing"],
                strict_hard_fail=intake["strict_hard_fail"],
                max_workers=payload.get("max_workers"),
                max_repair_attempts=int(payload.get("max_repair_attempts", 2)),
                skip_completed=bool(payload.get("skip_completed", False)),
            )
            state = stage_res["state"]
            state["defer_media"] = defer_media
            state["media_only"] = media_only
            state["media_status"] = rec["media_status"]
            rec["completed_stages"].append(lvl)
            rec["completed_columns"] = len(state.get("fields") or {})
            rec["current_stage"] = f"L{lvl}"
            rec["updated_at"] = _utc_now_iso()
            _persist_job_record(rec, persist_gcs=persist_gcs)
            if stage_res.get("status") == "HARD_FAIL" and intake["strict_hard_fail"]:
                halted_hard_fail = True
                rec["halted_stage"] = lvl
                break

        score_payload = {
            "content_type": content_type,
            "keyword": state.get("keyword", ""),
            "location": state.get("location", ""),
            "fields": state.get("fields", {}),
            "defer_media": defer_media,
            "media_only": media_only,
            "media_status": rec["media_status"],
            "stage_reports": list((state.get("stage_reports") or {}).values())
            if isinstance(state.get("stage_reports"), dict)
            else (state.get("stage_reports") or []),
        }
        ms = MASTERPIECE_MOD.score_pipeline_output(score_payload)
        state["masterpiece_score"] = ms
        pipeline_result = {
            "status": "HARD_FAIL" if halted_hard_fail else "PASS",
            "content_type": content_type,
            "keyword": state.get("keyword", ""),
            "location": state.get("location", ""),
            "defer_media": defer_media,
            "media_only": media_only,
            "media_status": rec["media_status"],
            "fields": state.get("fields", {}),
            "stage_reports": state.get("stage_reports", {}),
            "masterpiece_score": ms,
            "dry_run": dry_run,
        }
        summary, deliverables, gcs_upload = _assemble_response(pipeline_result, payload, upload_gcs)
        rec.update(
            {
                "status": "FAILED" if halted_hard_fail else "SUCCEEDED",
                "pipeline_status": pipeline_result["status"],
                "masterpiece_score": ms,
                "summary": summary,
                "deliverables": deliverables if bool(payload.get("include_deliverables", True)) else None,
                "gcs_upload": gcs_upload,
                "completed_at": _utc_now_iso(),
                "updated_at": _utc_now_iso(),
            }
        )
        _persist_job_record(rec, persist_gcs=persist_gcs)
        return rec
    except Exception as exc:
        rec.update(
            {
                "status": "FAILED",
                "error": f"{type(exc).__name__}: {exc}",
                "completed_at": _utc_now_iso(),
                "updated_at": _utc_now_iso(),
            }
        )
        _persist_job_record(rec, persist_gcs=persist_gcs)
        return rec


def _assemble_response(
    source: dict[str, Any], payload: dict[str, Any], upload: bool
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Compile deliverables; returns (summary, deliverables, gcs_upload)."""
    compiled = ASSEMBLE_MOD.compile_deliverables(source, site_base_url=payload.get("site_base_url"))
    if upload:
        gcs_upload = ASSEMBLE_MOD.upload_deliverable_bundle_to_gcs(
            compiled, _gcs_bucket(payload), payload.get("gcs_prefix")
        )
    else:
        gcs_upload = {"status": "skipped", "reason": "upload_gcs not requested"}
    return compiled["summary"], ASSEMBLE_MOD.deliverables_only(compiled), gcs_upload


def _intake(payload: dict[str, Any]) -> dict[str, Any]:
    """Map subject-independent user or Excel intake (single Col-1 structured cell, left Excel columns, or JSON) to runner args."""
    def pick(*names: str, default: Any = "") -> Any:
        for n in names:
            v = payload.get(n)
            if v not in (None, ""):
                return v
        return default

    raw_excel_row = payload.get("excel_row")
    raw_excel_brief = pick("excel_base_brief", "structured_description", "base_brief", "col_a", default=None)
    if raw_excel_row is None and isinstance(payload.get("csv_text"), str) and payload["csv_text"].strip():
        csv_rows = STAGE_RUNNER.parse_excel_csv_rows(payload["csv_text"])
        if csv_rows:
            raw_excel_row = csv_rows[0]

    raw_webpage_kind = str(
        pick("webpage_kind", "page_kind", "page_type", "content_type", "content_type_profile", default="")
    ).strip()
    parsed = STAGE_RUNNER.parse_excel_intake_row(
        raw_excel_row
        if raw_excel_row is not None
        else {
            "excel_base_brief": raw_excel_brief,
            "site_description": pick("site_description", "overall_site_description", "site_overview"),
            "content_type": pick("content_type", "content_type_profile", "page_type"),
            "webpage_kind": raw_webpage_kind,
            "keyword": pick("keyword", "main_keyword"),
            "topic": pick("topic", "topics", "page_topics_and_outcome"),
            "desired_outcome": pick("desired_outcome", "outcome"),
            "location": pick("location", "target_market"),
            "source_text": pick("source_text", "pasted_text", "brief"),
        }
    )

    merged_inputs = dict(parsed.get("initial_inputs") or {})
    if isinstance(payload.get("initial_inputs"), dict):
        merged_inputs.update(payload["initial_inputs"])

    raw_site_url = str(pick("site_base_url", "site_url", "L1-007", default="")).strip()
    if raw_site_url:
        merged_inputs.setdefault("site_base_url", raw_site_url)
        merged_inputs.setdefault("site_url", raw_site_url)
        merged_inputs.setdefault("L1-007", raw_site_url)

    return {
        "content_type": parsed["content_type"],
        "webpage_kind": str(
            pick("webpage_kind", "page_kind", default=parsed.get("webpage_kind") or parsed["content_type"])
        ),
        "keyword": parsed["keyword"],
        "location": parsed["location"],
        "topic": str(pick("topic", default=parsed["topic"])),
        "desired_outcome": str(pick("desired_outcome", "outcome", default=parsed["desired_outcome"])),
        "source_text": str(pick("source_text", "pasted_text", "brief", default=parsed["source_text"])),
        "site_description": str(pick("site_description", "overall_site_description", "site_overview", default=parsed["site_description"])),
        "excel_base_brief": parsed["excel_base_brief"],
        "initial_inputs": merged_inputs,
        "refinement_passes": int(pick("refinement_passes", "passes", default=1)),
        "use_batching": bool(payload.get("use_batching", True)),
        "batch_size": int(payload.get("batch_size", 6)),
        "use_council_deliberation": bool(payload.get("use_council_deliberation", payload.get("use_council", True))),
        "use_adaptive_routing": bool(payload.get("use_adaptive_routing", True)),
        "strict_hard_fail": bool(payload.get("strict_hard_fail", True)),
    }


_EVIDENCE_VAULT_LOCK = threading.Lock()
_EVIDENCE_VAULT_CACHE: dict[str, Any] = {}
_EVIDENCE_LLM_ROUTER: Any = None


def _reject_nonfinite_json_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _ev_has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _ev_has_path_traversal(raw_path: str) -> bool:
    posix_parts = PurePosixPath(raw_path.replace("\\", "/")).parts
    win_parts = PureWindowsPath(raw_path).parts
    return any(part == ".." for part in posix_parts) or any(part == ".." for part in win_parts)


def _validate_evidence_site_url(raw_value: Any, field_name: str = "site_url") -> tuple[str, str, str | None]:
    """Validate and normalize a domain or http(s) URL. Returns `(domain, base_url, error)`."""
    if not isinstance(raw_value, str):
        return "", "", f"Field {field_name!r} must be a string."
    cleaned = raw_value.strip()
    if not cleaned:
        return "", "", f"Field {field_name!r} must not be empty."
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return "", "", f"Field {field_name!r} must not contain whitespace or control characters."
    candidate = cleaned if "://" in cleaned else f"https://{cleaned}"
    try:
        parsed = urllib.parse.urlsplit(candidate)
        _ = parsed.port
    except ValueError as exc:
        return "", "", f"Invalid URL/domain in {field_name!r}: {exc}"
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return "", "", f"Field {field_name!r} must use http or https scheme."
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or ".." in host or host.startswith(".") or host.startswith("-"):
        return "", "", f"Invalid hostname in {field_name!r}."
    if parsed.username or parsed.password:
        return "", "", f"Field {field_name!r} must not embed credentials."
    port_suffix = f":{parsed.port}" if parsed.port is not None else ""
    host_fmt = f"[{host}]" if ":" in host else host
    return host, f"{scheme}://{host_fmt}{port_suffix}", None


def _resolve_required_evidence_site_url(payload: dict[str, Any]) -> tuple[str, str, str | None]:
    for key in ("site_url", "url", "site_base_url", "domain"):
        if key in payload and payload[key] is not None:
            return _validate_evidence_site_url(payload[key], key)
    return "", "", "Missing required field 'site_url'."


def _get_evidence_vault_store() -> Any:
    """Resolve the active Evidence Vault store (`_LOCAL_STATE_STORE`, `WATERFALL_EVIDENCE_VAULT_DIR`, or `/tmp/waterfall_evidence_vault`)."""
    if _LOCAL_STATE_STORE is not None and hasattr(_LOCAL_STATE_STORE, "get_site_evidence"):
        return _LOCAL_STATE_STORE

    lss_mod = _try_load_sibling("wf2_local_state_store", "local_state_store.py")
    if lss_mod is None or not hasattr(lss_mod, "LocalStateStore"):
        raise RuntimeError("local_state_store.py is not available for evidence vault persistence.")

    env_dir = os.getenv("WATERFALL_EVIDENCE_VAULT_DIR", "").strip()
    if env_dir:
        if _ev_has_control_or_null(env_dir) or _ev_has_path_traversal(env_dir):
            raise ValueError("Invalid WATERFALL_EVIDENCE_VAULT_DIR path.")
        vault_dir = Path(env_dir).expanduser().resolve()
    else:
        vault_dir = (Path(tempfile.gettempdir()) / "waterfall_evidence_vault").resolve()

    key = str(vault_dir)
    with _EVIDENCE_VAULT_LOCK:
        cached = _EVIDENCE_VAULT_CACHE.get(key)
        if cached is None:
            cached = lss_mod.LocalStateStore(vault_dir)
            _EVIDENCE_VAULT_CACHE[key] = cached
        return cached


def _load_evidence_modules() -> tuple[Any, Any, Any, Any]:
    """Load sibling evidence modules (`site_discovery`, `site_evidence_crawler`, `evidence_interview_engine`, `l4_904_evidence_gate`)."""
    sd_mod = _try_load_sibling("wf2_site_discovery", "site_discovery.py")
    crawler_mod = _try_load_sibling("wf2_site_evidence_crawler", "site_evidence_crawler.py")
    eie_mod = _try_load_sibling("wf2_evidence_interview_engine", "evidence_interview_engine.py")
    gate_mod = _try_load_sibling("wf2_l4_904_evidence_gate", "l4_904_evidence_gate.py")
    missing = [
        name
        for name, mod in (
            ("site_discovery.py", sd_mod),
            ("site_evidence_crawler.py", crawler_mod),
            ("evidence_interview_engine.py", eie_mod),
            ("l4_904_evidence_gate.py", gate_mod),
        )
        if mod is None
    ]
    if missing:
        raise RuntimeError(f"Required evidence module(s) unavailable: {', '.join(missing)}")
    return sd_mod, crawler_mod, eie_mod, gate_mod


def _validate_evidence_site_type(sd_mod: Any, raw_val: Any, default: str = "") -> tuple[str, str | None]:
    if raw_val is None:
        return default, None
    if not isinstance(raw_val, str):
        return "", "Field 'site_type' must be a string."
    cleaned = raw_val.strip().lower()
    if not cleaned:
        return default, None
    if cleaned not in sd_mod.SITE_TYPES:
        return "", f"Unsupported site_type {raw_val!r}. Allowed values: {', '.join(sd_mod.SITE_TYPES)}."
    return cleaned, None


def _handle_evidence_ingest(body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    """POST /v2/evidence/ingest — ingest inline pages, local files, or 403-resilient crawl + tailored questions."""
    if body is None or not isinstance(body, dict):
        return 400, {"status": "error", "error": "Request body must be a JSON object."}

    try:
        sd_mod, crawler_mod, eie_mod, gate_mod = _load_evidence_modules()
        vault_store = _get_evidence_vault_store()
    except Exception as exc:
        return 503, {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    domain, norm_site_url, url_err = _resolve_required_evidence_site_url(body)
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_keyword = body.get("keyword", "")
    if raw_keyword is None:
        raw_keyword = ""
    if not isinstance(raw_keyword, str):
        return 400, {"status": "error", "error": "Field 'keyword' must be a string."}
    keyword = raw_keyword.strip()
    if _ev_has_control_or_null(keyword):
        return 400, {"status": "error", "error": "Field 'keyword' contains forbidden control characters."}
    if len(keyword) > 240:
        return 400, {"status": "error", "error": "Field 'keyword' exceeds maximum length of 240 characters."}

    explicit_site_type, st_err = _validate_evidence_site_type(sd_mod, body.get("site_type"), default="")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    # Optional inline page records (critical for Cloud Run clients when target site returns HTTP 403)
    raw_inline_pages = body.get("pages")
    inline_pages: list[dict[str, Any]] = []
    if raw_inline_pages is not None:
        if not isinstance(raw_inline_pages, list):
            return 400, {"status": "error", "error": "Field 'pages' must be a list of page objects."}
        norm_fn = getattr(crawler_mod, "_normalize_json_page_dict", None)
        for idx, entry in enumerate(raw_inline_pages):
            if not isinstance(entry, dict):
                return 400, {"status": "error", "error": f"pages[{idx}] must be a JSON object."}
            if callable(norm_fn):
                inline_pages.append(
                    norm_fn(entry, default_url=norm_site_url, rel_path=f"inline#{idx}", source_file="inline")
                )
            else:
                copy_rec = dict(entry)
                copy_rec.setdefault("url", norm_site_url)
                inline_pages.append(copy_rec)

    raw_local_paths = body.get("local_paths")
    local_paths: list[str] = []
    if raw_local_paths is not None:
        if isinstance(raw_local_paths, str):
            raw_list: list[Any] = [raw_local_paths] if raw_local_paths.strip() else []
        elif isinstance(raw_local_paths, list):
            raw_list = raw_local_paths
        else:
            return 400, {"status": "error", "error": "Field 'local_paths' must be a list of path strings."}
        for entry in raw_list:
            if not isinstance(entry, str) or not entry.strip():
                return 400, {"status": "error", "error": "Every entry in 'local_paths' must be a non-empty string."}
            cleaned_p = entry.strip()
            if _ev_has_control_or_null(cleaned_p) or _ev_has_path_traversal(cleaned_p):
                return 400, {
                    "status": "error",
                    "error": f"Rejected unsafe path in 'local_paths': {cleaned_p!r}.",
                }
            local_paths.append(cleaned_p)

    raw_crawl = body.get("crawl")
    if raw_crawl is not None and not isinstance(raw_crawl, bool):
        return 400, {"status": "error", "error": "Field 'crawl' must be a boolean."}
    do_crawl = raw_crawl if raw_crawl is not None else (len(inline_pages) == 0 and len(local_paths) == 0)

    raw_max_pages = body.get("max_pages", crawler_mod.DEFAULT_MAX_PAGES)
    if (
        isinstance(raw_max_pages, bool)
        or not isinstance(raw_max_pages, int)
        or raw_max_pages < 1
        or raw_max_pages > crawler_mod.MAX_ALLOWED_PAGES
    ):
        return 400, {
            "status": "error",
            "error": f"Field 'max_pages' must be an integer between 1 and {crawler_mod.MAX_ALLOWED_PAGES}.",
        }

    raw_timeout = body.get("timeout_seconds", crawler_mod.DEFAULT_TIMEOUT_SECONDS)
    if (
        isinstance(raw_timeout, bool)
        or not isinstance(raw_timeout, (int, float))
        or not math.isfinite(float(raw_timeout))
        or float(raw_timeout) <= 0
        or float(raw_timeout) > 30.0
    ):
        return 400, {
            "status": "error",
            "error": "Field 'timeout_seconds' must be a finite number between 0 and 30.",
        }
    timeout_seconds = float(raw_timeout)

    raw_use_ai = body.get("use_ai_questions")
    if raw_use_ai is None and "use_llm" in body:
        raw_use_ai = body.get("use_llm")
    if raw_use_ai is not None and not isinstance(raw_use_ai, bool):
        return 400, {"status": "error", "error": "Field 'use_ai_questions' must be a boolean."}
    use_ai_questions = bool(raw_use_ai) if raw_use_ai is not None else False

    router_mod = _try_load_sibling("wf2_local_llm_router", "local_llm_router.py")
    raw_ai_model = body.get("llm_model") if body.get("llm_model") is not None else body.get("model")
    chosen_ai_model: str | None = None
    if raw_ai_model is not None:
        if not isinstance(raw_ai_model, str):
            return 400, {"status": "error", "error": "Field 'llm_model' must be a string."}
        cleaned_ai_model = raw_ai_model.strip()
        if cleaned_ai_model and cleaned_ai_model.lower() != "auto":
            is_sft = (
                bool(router_mod.is_prohibited_sft_model(cleaned_ai_model))
                if router_mod is not None and callable(getattr(router_mod, "is_prohibited_sft_model", None))
                else ("legalai-sft" in cleaned_ai_model.lower())
            )
            if is_sft:
                return 400, {
                    "status": "error",
                    "error": (
                        f"Model '{cleaned_ai_model}' is a LegalAI Gemini SFT model "
                        "and cannot be routed via local_llm_router."
                    ),
                }
            chosen_ai_model = cleaned_ai_model

    pages: list[dict[str, Any]] = list(inline_pages)
    blocked = False
    blocked_reason = ""
    fallback_hint = ""
    crawl_errors: list[str] = []

    if local_paths:
        local_res = crawler_mod.ingest_local_site_files(local_paths, site_url=norm_site_url)
        pages.extend(local_res.get("pages") or [])
        crawl_errors.extend(local_res.get("errors") or [])

    if do_crawl:
        crawl_res = crawler_mod.crawl_site_pages(
            norm_site_url,
            max_pages=raw_max_pages,
            timeout_seconds=timeout_seconds,
        )
        pages.extend(crawl_res.get("pages") or [])
        blocked = bool(crawl_res.get("blocked", False))
        blocked_reason = str(crawl_res.get("blocked_reason") or "")
        fallback_hint = str(crawl_res.get("fallback_hint") or "")
        crawl_errors.extend(crawl_res.get("errors") or [])

    extracted = eie_mod.extract_evidence_from_site_content(pages, norm_site_url)
    site_profile = dict(extracted["site_profile"])
    if explicit_site_type:
        site_profile["site_type"] = explicit_site_type
    extracted_evidence = list(extracted["extracted_evidence"])

    existing_vault = vault_store.get_site_evidence(norm_site_url, verified_only=False)
    existing_evidence = list(existing_vault["items"])
    verified_fps = {str(it["fingerprint"]) for it in existing_evidence if it.get("verified")}
    verified_existing = [it for it in existing_evidence if it.get("verified")]

    new_unverified = [
        item for item in extracted_evidence if str(item.get("fingerprint") or "") not in verified_fps
    ]
    if new_unverified:
        vault_store.save_site_evidence(norm_site_url, new_unverified, replace=False)

    llm_callable = None
    router_fallback_reason = ""
    if use_ai_questions:
        active_router = _EVIDENCE_LLM_ROUTER
        if active_router is None and router_mod is not None and hasattr(router_mod, "LocalLLMRouter"):
            active_router = router_mod.LocalLLMRouter()
        if active_router is None:
            router_fallback_reason = "no_local_llm_provider_configured"
        else:
            try:
                candidates = active_router.select_candidates()
            except Exception as exc:
                candidates = []
                router_fallback_reason = f"{type(exc).__name__}: {exc}"
            if candidates:
                def _cloud_router_callable(prompt: str) -> str:
                    res = active_router.complete(
                        [
                            {
                                "role": "system",
                                "content": (
                                    "You are a factual SEO/GEO first-party evidence interviewer. "
                                    "Return strictly valid RFC-8259 JSON only."
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        model=chosen_ai_model,
                        temperature=0.2,
                    )
                    return str(res.get("content") or "")

                llm_callable = _cloud_router_callable
            elif not router_fallback_reason:
                router_fallback_reason = "no_local_llm_provider_configured"

    interview = eie_mod.generate_tailored_questions(
        site_url=norm_site_url,
        keyword=keyword,
        site_profile=site_profile,
        extracted_evidence=extracted_evidence,
        existing_evidence=verified_existing,
        llm_callable=llm_callable,
    )
    if router_fallback_reason and not interview.get("llm_fallback_reason"):
        interview = {**interview, "llm_fallback_reason": router_fallback_reason}

    session_keyword = keyword or "(site discovery)"
    session = vault_store.save_interview_session(
        site_url=norm_site_url,
        keyword=session_keyword,
        questions=interview["questions"],
        answers=[],
        status="in_progress",
    )

    readiness = gate_mod.evaluate_evidence_readiness(
        verified_existing,
        site_type=str(site_profile.get("site_type") or "general"),
    )

    return 200, {
        "status": "ok",
        "site_url": norm_site_url,
        "domain": domain,
        "keyword": keyword,
        "site_profile": site_profile,
        "pages_ingested": len(pages),
        "blocked": blocked,
        "blocked_reason": blocked_reason,
        "fallback_hint": fallback_hint,
        "crawl_errors": crawl_errors,
        "extracted_evidence": extracted_evidence,
        "existing_evidence": existing_evidence,
        "use_ai_questions": use_ai_questions,
        "generation_mode": interview["generation_mode"],
        "llm_fallback_reason": str(interview.get("llm_fallback_reason") or ""),
        "questions": interview["questions"],
        "interview": interview,
        "session_id": session["session_id"],
        "readiness": readiness,
    }


def _handle_evidence_interview_submit(body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    """POST /v2/evidence/interview/submit — compile verified answers + extracted claims & score L4-904."""
    if body is None or not isinstance(body, dict):
        return 400, {"status": "error", "error": "Request body must be a JSON object."}

    try:
        sd_mod, _crawler_mod, eie_mod, gate_mod = _load_evidence_modules()
        vault_store = _get_evidence_vault_store()
    except Exception as exc:
        return 503, {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    domain, norm_site_url, url_err = _resolve_required_evidence_site_url(body)
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_keyword = body.get("keyword", "")
    if raw_keyword is None:
        raw_keyword = ""
    if not isinstance(raw_keyword, str):
        return 400, {"status": "error", "error": "Field 'keyword' must be a string."}
    keyword = raw_keyword.strip()
    if _ev_has_control_or_null(keyword):
        return 400, {"status": "error", "error": "Field 'keyword' contains forbidden control characters."}

    if "qa_pairs" not in body and "verified_extracted" not in body:
        return 400, {
            "status": "error",
            "error": "Provide at least one of 'qa_pairs' or 'verified_extracted'.",
        }

    qa_pairs = body.get("qa_pairs", [])
    if qa_pairs is None:
        qa_pairs = []
    if not isinstance(qa_pairs, list):
        return 400, {"status": "error", "error": "Field 'qa_pairs' must be a list."}

    verified_extracted = body.get("verified_extracted", [])
    if verified_extracted is None:
        verified_extracted = []
    if not isinstance(verified_extracted, list):
        return 400, {"status": "error", "error": "Field 'verified_extracted' must be a list."}

    resolved_site_type, st_err = _validate_evidence_site_type(sd_mod, body.get("site_type"), default="general")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    raw_draft = body.get("draft_text", "")
    if raw_draft is None:
        raw_draft = ""
    if not isinstance(raw_draft, str):
        return 400, {"status": "error", "error": "Field 'draft_text' must be a string."}

    compiled = eie_mod.compile_interview_answers_to_evidence(
        site_url=norm_site_url,
        qa_pairs=qa_pairs,
        verified_extracted=verified_extracted,
        site_type=resolved_site_type,
    )

    if compiled["verified_items"]:
        vault_store.save_site_evidence(norm_site_url, compiled["verified_items"], replace=False)

    vault_verified = vault_store.get_site_evidence(norm_site_url, verified_only=True)
    canonical_verified = list(vault_verified["first_party_evidence"])

    readiness = gate_mod.evaluate_evidence_readiness(
        canonical_verified,
        site_type=resolved_site_type,
        draft_text=raw_draft,
    )

    session_keyword = keyword or "(site discovery)"
    prev_session = vault_store.get_latest_interview_session(norm_site_url, keyword=session_keyword)
    session_questions = list(prev_session["questions"]) if isinstance(prev_session, dict) else []
    session = vault_store.save_interview_session(
        site_url=norm_site_url,
        keyword=session_keyword,
        questions=session_questions,
        answers=qa_pairs,
        status="completed",
    )

    return 200, {
        "status": "ok",
        "site_url": norm_site_url,
        "domain": domain,
        "keyword": keyword,
        "site_type": resolved_site_type,
        "first_party_evidence": canonical_verified,
        "verified_items": list(vault_verified["items"]),
        "evidence_count": len(canonical_verified),
        "compiled": {
            "newly_compiled_count": compiled["evidence_count"],
            "skipped_answers_count": compiled["skipped_answers_count"],
            "sha256": compiled["sha256"],
            "l4_904_ready": compiled["l4_904_ready"],
        },
        "session_id": session["session_id"],
        "readiness": readiness,
        "l4_904_status": readiness["l4_904_status"],
        "l6_501_status": readiness["l6_501_status"],
        "l6_501_score": readiness["l6_501_score"],
        "l6_502_status": readiness["l6_502_status"],
        "actionable_gaps": readiness["actionable_gaps"],
    }


def _handle_evidence_vault_get(query: dict[str, str]) -> tuple[int, dict[str, Any]]:
    """GET /v2/evidence/vault — list all sites or inspect a site's stored evidence & live L4-904 readiness."""
    try:
        sd_mod, _crawler_mod, _eie_mod, gate_mod = _load_evidence_modules()
        vault_store = _get_evidence_vault_store()
    except Exception as exc:
        return 503, {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    raw_site_url = str(query.get("site_url") or query.get("domain") or "").strip()
    if not raw_site_url:
        sites = vault_store.list_evidence_sites()
        return 200, {
            "status": "ok",
            "site_count": len(sites),
            "sites": sites,
        }

    _domain, norm_site_url, url_err = _validate_evidence_site_url(raw_site_url, "site_url")
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_verified_only = str(query.get("verified_only") or "").strip().lower()
    if raw_verified_only in ("", "false", "0", "no"):
        verified_only = False
    elif raw_verified_only in ("true", "1", "yes"):
        verified_only = True
    else:
        return 400, {
            "status": "error",
            "error": "Query parameter 'verified_only' must be 'true' or 'false'.",
        }

    resolved_site_type, st_err = _validate_evidence_site_type(sd_mod, query.get("site_type"), default="general")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    vault = vault_store.get_site_evidence(norm_site_url, verified_only=verified_only)
    verified_vault = vault if verified_only else vault_store.get_site_evidence(norm_site_url, verified_only=True)
    readiness = gate_mod.evaluate_evidence_readiness(
        verified_vault["first_party_evidence"],
        site_type=resolved_site_type,
    )
    latest_session = vault_store.get_latest_interview_session(norm_site_url)

    return 200, {
        "status": "ok",
        **vault,
        "site_type": resolved_site_type,
        "readiness": readiness,
        "l4_904_status": readiness["l4_904_status"],
        "l6_501_status": readiness["l6_501_status"],
        "l6_501_score": readiness["l6_501_score"],
        "l6_502_status": readiness["l6_502_status"],
        "actionable_gaps": readiness["actionable_gaps"],
        "latest_session": latest_session,
    }


def _handle_evidence_vault_delete(
    query: dict[str, str],
    body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """DELETE /v2/evidence/vault?site_url=...&fingerprint=... — delete a single stored evidence item."""
    try:
        sd_mod, _crawler_mod, _eie_mod, gate_mod = _load_evidence_modules()
        vault_store = _get_evidence_vault_store()
    except Exception as exc:
        return 503, {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    raw_site_url = str(
        query.get("site_url")
        or query.get("domain")
        or ((body or {}).get("site_url") if isinstance(body, dict) else "")
        or ""
    ).strip()
    if not raw_site_url:
        return 400, {"status": "error", "error": "Missing required query parameter 'site_url'."}

    _domain, norm_site_url, url_err = _validate_evidence_site_url(raw_site_url, "site_url")
    if url_err:
        return 400, {"status": "error", "error": url_err}

    raw_fp = str(
        query.get("fingerprint")
        or ((body or {}).get("fingerprint") if isinstance(body, dict) else "")
        or ""
    ).strip()
    if not raw_fp:
        return 400, {"status": "error", "error": "Missing required query parameter 'fingerprint'."}

    resolved_site_type, st_err = _validate_evidence_site_type(sd_mod, query.get("site_type"), default="general")
    if st_err:
        return 400, {"status": "error", "error": st_err}

    try:
        deleted_res = vault_store.delete_site_evidence_item(norm_site_url, raw_fp)
    except ValueError as exc:
        return 400, {"status": "error", "error": str(exc)}

    remaining_verified = vault_store.get_site_evidence(norm_site_url, verified_only=True)
    readiness = gate_mod.evaluate_evidence_readiness(
        remaining_verified["first_party_evidence"],
        site_type=resolved_site_type,
    )
    return 200, {
        "status": "ok",
        **deleted_res,
        "readiness": readiness,
        "l4_904_status": readiness["l4_904_status"],
        "l6_501_status": readiness["l6_501_status"],
        "l6_501_score": readiness["l6_501_score"],
        "l6_502_status": readiness["l6_502_status"],
    }


_HANDOFF_PRIORITIES: frozenset[str] = frozenset({"high", "medium", "low"})
_HANDOFF_COUNTRY_RE = re.compile(r"\A[a-z]{2}\Z")
_HANDOFF_DOMAIN_HOST_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)
_HANDOFF_BEARER_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._\-~+/=]{6,}")
_HANDOFF_BASIC_RE = re.compile(r"(?i)\b(Basic)\s+[A-Za-z0-9+/=]{8,}")
_HANDOFF_KEY_PATTERN_RE = re.compile(
    r"\b(?:sk-(?:proj-|or-v1-|ant-|lf-|deepseek-|qwen-|proxy-)?|pk-lf-|AIza)[A-Za-z0-9_\-]{8,}\b"
)
_HANDOFF_TOKEN_KV_RE = re.compile(r"(?i)\b((?:x-silo-token|api[_-]?key|silo_token|token)\s*[=:]\s*)[^\s,;\"'&]+")
_HANDOFF_HTTP_404_RE = re.compile(r"\bHTTP\s*404\b", re.IGNORECASE)
_HANDOFF_SECRET_KEY_MARKERS: tuple[str, ...] = (
    "API_KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "CREDENTIAL",
    "PRIVATE_KEY",
    "AUTH",
)


def _is_valid_handoff_host(host: str) -> bool:
    """Return True for localhost, valid IP literals, or multi-label DNS hostnames."""
    if not host or len(host) > 253:
        return False
    if host == "localhost":
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return "." in host and bool(_HANDOFF_DOMAIN_HOST_RE.match(host))


def _validate_handoff_domain(raw_domain: Any) -> tuple[str, str | None]:
    """Validate and normalize a handoff `domain` query parameter to a clean hostname."""
    if raw_domain is None or not isinstance(raw_domain, str) or not raw_domain.strip():
        return "", "Missing required query parameter 'domain'."
    cleaned = raw_domain.strip()
    if len(cleaned) > 2048:
        return "", "Query parameter 'domain' is too long."
    if "\\" in cleaned or ".." in cleaned:
        return "", "Invalid hostname or URL in query parameter 'domain'."
    if "://" not in cleaned and any(ch in cleaned for ch in ("/", "?", "#", "@")):
        return "", "Invalid hostname or URL in query parameter 'domain'."
    dom, _base_url, err = _validate_evidence_site_url(cleaned, "domain")
    if err or not dom or not _is_valid_handoff_host(dom):
        return "", err or "Invalid hostname in query parameter 'domain'."
    return dom, None


def _validate_handoff_page_id(raw_page_id: Any) -> tuple[str, str | None]:
    """Validate a handoff `page_id` query parameter against traversal, length, and control chars."""
    if raw_page_id is None or not isinstance(raw_page_id, str) or raw_page_id == "":
        return "", "Missing required query parameter 'page_id'."
    if len(raw_page_id) > 120:
        return "", "Query parameter 'page_id' must be 120 characters or fewer."
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw_page_id):
        return "", "Query parameter 'page_id' must not contain whitespace or control characters."
    if "/" in raw_page_id or "\\" in raw_page_id or ".." in raw_page_id:
        return "", "Query parameter 'page_id' contains invalid path characters."
    return raw_page_id, None


def _validate_handoff_country(raw_country: Any) -> tuple[str, str | None]:
    """Validate and normalize a handoff `country` query parameter to 2 lowercase ASCII letters."""
    if raw_country is None or not isinstance(raw_country, str):
        return "", "Query parameter 'country' must be a 2-letter lowercase ASCII country code (e.g. 'gb')."
    cleaned = raw_country.strip().lower()
    if not _HANDOFF_COUNTRY_RE.match(cleaned):
        return "", "Query parameter 'country' must be a 2-letter lowercase ASCII country code (e.g. 'gb')."
    return cleaned, None


def _format_optional_handoff_int_header(val: Any) -> str | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return str(int(val))
    except (TypeError, ValueError):
        return None


def _sanitize_handoff_disposition_filename(filename: str) -> str:
    cleaned = "".join(ch for ch in str(filename or "artifact") if ord(ch) >= 32 and ch not in ('"', "\\", "/", ";"))
    cleaned = cleaned.strip()
    return cleaned or "artifact"


def _collect_handoff_secret_values() -> tuple[str, ...]:
    vals: set[str] = set()
    silo_tok = str(os.getenv("SEARCH_SILO_API_TOKEN") or "").strip()
    if len(silo_tok) >= 4:
        vals.add(silo_tok)
    known_vars: set[str] = {"SEARCH_SILO_API_TOKEN"}
    env_loader = _try_load_sibling("local_env_loader", "local_env_loader.py")
    if env_loader is not None:
        known_vars.update(getattr(env_loader, "KNOWN_SECRET_VARS", ()))
    is_secret_fn = getattr(env_loader, "is_secret_key", None) if env_loader is not None else None
    for key, raw_val in os.environ.items():
        upper_key = key.upper()
        is_secret = key in known_vars or (
            callable(is_secret_fn) and bool(is_secret_fn(key))
        ) or any(marker in upper_key for marker in _HANDOFF_SECRET_KEY_MARKERS)
        if is_secret:
            cleaned = str(raw_val or "").strip()
            if len(cleaned) >= 8:
                vals.add(cleaned)
    return tuple(sorted(vals, key=len, reverse=True))


def _redact_handoff_error(err: Any, silo_mod: Any = None) -> str:
    """Redact configured secrets, bearer tokens, and key patterns from handoff error messages."""
    text = str(err or "").strip() or "Upstream Search Silo handoff error."
    secret_values = _collect_handoff_secret_values()
    redacted = text
    for sec in secret_values:
        if sec in redacted:
            redacted = redacted.replace(sec, "[REDACTED]")
    redacted = _HANDOFF_BEARER_RE.sub(r"\1 [REDACTED]", redacted)
    redacted = _HANDOFF_BASIC_RE.sub(r"\1 [REDACTED]", redacted)
    redacted = _HANDOFF_KEY_PATTERN_RE.sub("[REDACTED]", redacted)
    redact_fn = getattr(silo_mod, "_redact_secrets", None) if silo_mod is not None else None
    if callable(redact_fn):
        redacted = str(redact_fn(redacted, secret_values))
    return _HANDOFF_TOKEN_KV_RE.sub(r"\1[REDACTED]", redacted)


def _is_upstream_handoff_404(exc: Exception) -> bool:
    if getattr(exc, "code", None) == 404 or getattr(exc, "status_code", None) == 404:
        return True
    return bool(_HANDOFF_HTTP_404_RE.search(str(exc)))


def _load_silo_bridge_module(endpoint: str) -> tuple[Any | None, tuple[int, dict[str, Any]] | None]:
    try:
        existing = sys.modules.get("local_search_silo_bridge")
        if existing is not None:
            return existing, None
        if str(SCRIPT_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPT_DIR))
        import local_search_silo_bridge as silo_mod

        return silo_mod, None
    except Exception as exc:
        return None, (
            501,
            {
                "status": "not_implemented",
                "error": f"Search Silo bridge unavailable: {_redact_handoff_error(exc)}",
                "endpoint": endpoint,
            },
        )


def _handle_handoff_map_request(raw_qs: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    """Read-only proxy for `local_search_silo_bridge.fetch_handoff_map` with optional priority filter."""
    raw_domain = raw_qs["domain"][-1] if raw_qs.get("domain") else None
    domain, dom_err = _validate_handoff_domain(raw_domain)
    if dom_err:
        return 400, {"status": "error", "error": dom_err}

    priority: str | None = None
    if "priority" in raw_qs:
        priority = str(raw_qs["priority"][-1]).strip().lower()
        if priority not in _HANDOFF_PRIORITIES:
            return 400, {
                "status": "error",
                "error": "Query parameter 'priority' must be one of: high, medium, low.",
            }

    silo_mod, err_resp = _load_silo_bridge_module("/v2/handoff/map")
    if err_resp is not None or silo_mod is None:
        return err_resp or (501, {"status": "not_implemented", "error": "Search Silo bridge unavailable."})

    try:
        raw_map = silo_mod.fetch_handoff_map(domain)
    except Exception as exc:
        return 502, {"status": "error", "error": _redact_handoff_error(exc, silo_mod)}

    if not isinstance(raw_map, dict):
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff map returned an unexpected payload.",
        }

    result = copy.deepcopy(raw_map)
    if priority is not None:
        pages = result.get("pages")
        pages_list = pages if isinstance(pages, list) else []
        filtered_pages = [
            page
            for page in pages_list
            if isinstance(page, dict) and str(page.get("priority") or "").strip().lower() == priority
        ]
        result["pages"] = filtered_pages
        result["filter_priority"] = priority
        result["filtered_count"] = len(filtered_pages)
    return 200, result


def _handle_handoff_page_request(raw_qs: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    """Read-only proxy for `local_search_silo_bridge.fetch_handoff_page` preserving verbatim payloads."""
    raw_domain = raw_qs["domain"][-1] if raw_qs.get("domain") else None
    domain, dom_err = _validate_handoff_domain(raw_domain)
    if dom_err:
        return 400, {"status": "error", "error": dom_err}

    raw_page_id = raw_qs["page_id"][-1] if raw_qs.get("page_id") else None
    page_id, pid_err = _validate_handoff_page_id(raw_page_id)
    if pid_err:
        return 400, {"status": "error", "error": pid_err}

    silo_mod, err_resp = _load_silo_bridge_module("/v2/handoff/page")
    if err_resp is not None or silo_mod is None:
        return err_resp or (501, {"status": "not_implemented", "error": "Search Silo bridge unavailable."})

    try:
        raw_page = silo_mod.fetch_handoff_page(domain, page_id)
    except Exception as exc:
        status_code = 404 if _is_upstream_handoff_404(exc) else 502
        return status_code, {"status": "error", "error": _redact_handoff_error(exc, silo_mod)}

    if not isinstance(raw_page, dict):
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff page returned an unexpected payload.",
        }
    return 200, copy.deepcopy(raw_page)


def _handle_handoff_bundle_zip_request(raw_qs: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
    """Read-only proxy for `local_search_silo_bridge.fetch_handoff_bundle_zip` returning raw ZIP bytes."""
    raw_domain = raw_qs["domain"][-1] if raw_qs.get("domain") else None
    domain, dom_err = _validate_handoff_domain(raw_domain)
    if dom_err:
        return 400, {"status": "error", "error": dom_err}

    country: str | None = None
    if "country" in raw_qs:
        raw_country = raw_qs["country"][-1] if raw_qs["country"] else None
        country, country_err = _validate_handoff_country(raw_country)
        if country_err:
            return 400, {"status": "error", "error": country_err}

    silo_mod, err_resp = _load_silo_bridge_module("/v2/handoff/bundle.zip")
    if err_resp is not None or silo_mod is None:
        return err_resp or (501, {"status": "not_implemented", "error": "Search Silo bridge unavailable."})

    try:
        bundle_result = silo_mod.fetch_handoff_bundle_zip(domain, country=country)
    except Exception as exc:
        return 502, {"status": "error", "error": _redact_handoff_error(exc, silo_mod)}

    if (
        not isinstance(bundle_result, tuple)
        or len(bundle_result) != 2
        or not isinstance(bundle_result[0], (bytes, bytearray))
        or not isinstance(bundle_result[1], dict)
    ):
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff bundle returned an unexpected payload.",
        }

    zip_bytes = bytes(bundle_result[0])
    if not zip_bytes:
        return 502, {
            "status": "error",
            "error": "Upstream Search Silo handoff bundle returned an empty ZIP payload.",
        }

    meta = bundle_result[1]
    safe_domain = re.sub(r"[^A-Za-z0-9._-]+", "-", domain).strip(".-") or "site"
    filename = _sanitize_handoff_disposition_filename(f"handoff-{safe_domain}.zip")
    headers_out: dict[str, str] = {
        "Content-Type": "application/zip",
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    total_pages_hdr = _format_optional_handoff_int_header(meta.get("x_handoff_total_pages"))
    if total_pages_hdr is not None:
        headers_out["X-Handoff-Total-Pages"] = total_pages_hdr
    problems_count_hdr = _format_optional_handoff_int_header(meta.get("x_handoff_problems_count"))
    if problems_count_hdr is not None:
        headers_out["X-Handoff-Problems-Count"] = problems_count_hdr

    return 200, {
        "status": "ok",
        "domain": domain,
        "country": country,
        "filename": filename,
        "content_type": "application/zip",
        "bytes": len(zip_bytes),
        "meta": copy.deepcopy(meta),
        "headers": headers_out,
        "body_bytes": zip_bytes,
    }


def dispatch_request(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    query: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Pure request dispatcher (directly unit-testable without opening sockets)."""
    if body is not None and not isinstance(body, dict):
        return 400, {"error": "Request body must be a JSON object."}
    payload = body or {}
    try:
        split = urllib.parse.urlsplit(path)
    except ValueError:
        return 400, {"status": "error", "error": "Malformed request path."}
    clean_path = split.path.rstrip("/") or "/"
    raw_qs = urllib.parse.parse_qs(split.query, keep_blank_values=True)
    parsed_query = {k: v[-1] for k, v in urllib.parse.parse_qs(split.query).items() if v}
    if isinstance(query, dict):
        for qk, qv in query.items():
            if qv is not None:
                parsed_query[str(qk)] = str(qv)
                raw_qs[str(qk)] = [str(qv)]
    query = parsed_query

    if clean_path == "/v2/handoff/map":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/handoff/map is read-only.",
            }
        return _handle_handoff_map_request(raw_qs)

    if clean_path == "/v2/handoff/page":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/handoff/page is read-only.",
            }
        return _handle_handoff_page_request(raw_qs)

    if clean_path == "/v2/handoff/bundle.zip":
        if method != "GET":
            return 405, {
                "status": "error",
                "error": "GET /v2/handoff/bundle.zip is read-only.",
            }
        return _handle_handoff_bundle_zip_request(raw_qs)

    if clean_path == "/v2/evidence/ingest":
        if method != "POST":
            return 405, {"status": "error", "error": "Use POST /v2/evidence/ingest with a JSON request body."}
        return _handle_evidence_ingest(body)

    if clean_path == "/v2/evidence/interview/submit":
        if method != "POST":
            return 405, {
                "status": "error",
                "error": "Use POST /v2/evidence/interview/submit with a JSON request body.",
            }
        return _handle_evidence_interview_submit(body)

    if clean_path == "/v2/evidence/vault":
        if method == "GET":
            return _handle_evidence_vault_get(query)
        if method == "DELETE":
            return _handle_evidence_vault_delete(query, body=body)
        return 405, {"status": "error", "error": "Use GET or DELETE /v2/evidence/vault."}

    if method == "GET" and clean_path in ("/", "/health"):
        bundle = STAGE_RUNNER.load_enterprise_bundle()
        active_count = sum(1 for f in bundle["fields"] if f.get("is_active", True))
        retired_count = sum(1 for f in bundle["fields"] if not f.get("is_active", True))
        lf = LANGFUSE_MOD.LangfuseClientV2()
        return 200, {
            "status": "ok",
            "service": "seo-waterfall-v2-runner",
            "architecture_version": bundle["routing"].get("architecture_version", "3.0"),
            "active_fields": active_count,
            "retired_fields": retired_count,
            "content_types": list(bundle["templates"].keys()),
            "validation_rules": len(bundle["rules"]),
            "langfuse_configured": lf.configured,
            "langfuse_mode": "live" if lf.configured else "buffered_dry_run",
        }

    if method == "GET" and clean_path == "/v2/manifest":
        content_type = query.get("content_type") or payload.get("content_type", "landing_page_sales")
        try:
            return 200, STAGE_RUNNER.get_stage_manifest(content_type=content_type)
        except ValueError as exc:
            return 400, {"error": str(exc)}

    if method == "GET" and clean_path == "/v2/column-wiring-audit":
        include_cols = str(query.get("include_columns", "true")).lower() in ("1", "true", "yes")
        stage_q = query.get("stage_level")
        stage_lvl = int(stage_q) if stage_q and str(stage_q).isdigit() else None
        ct_q = query.get("content_type") or None
        return 200, _audit_column_wiring(
            include_columns=include_cols,
            stage_level=stage_lvl,
            content_type=ct_q,
        )

    if method == "GET" and clean_path == "/v2/jobs/status":
        job_id = str(query.get("job_id") or payload.get("job_id") or "").strip()
        if not job_id:
            return 400, {"error": "Missing required query parameter `job_id`."}
        if not _validate_job_id(job_id):
            return 400, {"error": f"Invalid `job_id`: {job_id!r}."}
        try:
            rec = _load_job_record(job_id, query.get("gcs_bucket"))
        except GCSStateError as exc:
            return 503, {
                "status": "error",
                "error": "GCS_JOB_READ_FAILED",
                "message": str(exc),
                "job_id": job_id,
            }
        if rec is None:
            return 404, {"error": f"Job not found: {job_id}"}
        return 200, {"status": "ok", "job": rec}

    if method == "GET" and clean_path == "/v2/jobs/wave-plan":
        archetype_id = str(
            query.get("archetype_id") or query.get("content_type") or payload.get("archetype_id") or "landing_page_sales"
        ).strip()
        max_cols_raw = query.get("max_llm_cols_per_wave") or payload.get("max_llm_cols_per_wave") or 4
        try:
            if isinstance(max_cols_raw, bool):
                raise ValueError(f"Invalid max_llm_cols_per_wave: {max_cols_raw!r}")
            max_cols = max(1, min(12, int(max_cols_raw)))
        except (TypeError, ValueError):
            return 400, {"error": f"Invalid integer for `max_llm_cols_per_wave`: {max_cols_raw!r}."}
        defer_media_flag = str(query.get("defer_media", payload.get("defer_media", ""))).strip().lower() in ("1", "true", "yes")
        media_only_flag = str(query.get("media_only", payload.get("media_only", ""))).strip().lower() in ("1", "true", "yes")
        fill_all_flag = str(query.get("fill_all_columns", payload.get("fill_all_columns", ""))).strip().lower() in ("1", "true", "yes")
        try:
            wave_plan_kwargs: dict[str, Any] = {
                "max_llm_cols_per_wave": max_cols,
                "defer_media": defer_media_flag,
                "media_only": media_only_flag,
            }
            try:
                if "fill_all_columns" in inspect.signature(_build_server_wave_plan).parameters:
                    wave_plan_kwargs["fill_all_columns"] = fill_all_flag
            except (TypeError, ValueError):
                pass
            waves = _build_server_wave_plan(archetype_id, **wave_plan_kwargs)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        return 200, {
            "status": "ok",
            "archetype_id": archetype_id,
            "max_llm_cols_per_wave": max_cols,
            "defer_media": defer_media_flag,
            "media_only": media_only_flag,
            "wave_count": len(waves),
            "total_columns": sum(int(w.get("column_count", len(w.get("field_ids", [])))) for w in waves),
            "waves": waves,
        }

    if method == "GET" and clean_path == "/v2/self-improve-ledger":
        evolver = _try_load_sibling("wf2_prompt_evolver", "dynamic_prompt_evolver.py")
        ledger_summary: dict[str, Any]
        if evolver is not None and hasattr(evolver, "get_evolution_ledger_summary"):
            try:
                ledger_summary = evolver.get_evolution_ledger_summary()
            except Exception as exc:
                ledger_summary = {"status": "error", "error": f"{type(exc).__name__}: {exc}", "entries": []}
        else:
            ledger_summary = {"status": "unavailable", "entries": []}
        routing_meta: dict[str, Any] = {}
        try:
            policy = STAGE_RUNNER.refresh_adaptive_routing_policy(dry_run=True, force=False)
            if isinstance(policy, dict):
                routing_meta = {
                    "policy_version": policy.get("policy_version"),
                    "generated_at": policy.get("generated_at"),
                    "telemetry_window": policy.get("telemetry_window"),
                    "gcs_state_sync": policy.get("gcs_state_sync"),
                }
        except Exception as exc:
            routing_meta = {"error": f"{type(exc).__name__}: {exc}"}
        return 200, {
            "status": "ok",
            "evolution_ledger": ledger_summary,
            "routing_override_metadata": routing_meta,
        }

    if method == "GET" and clean_path == "/v2/provider-circuit-status":
        if str(query.get("probe") or "").strip().lower() in ("1", "true", "yes"):
            return 405, {
                "status": "error",
                "error": "Active provider probes are not permitted on GET; use POST /v2/provider-circuit-status.",
            }
        now_mono = time.monotonic()
        depleted_map = getattr(STAGE_RUNNER, "_DEPLETED_MODELS_UNTIL", {}) or {}
        depleted_entries: list[dict[str, Any]] = []
        for model_id, until_ts in sorted(depleted_map.items()):
            remaining = max(0.0, float(until_ts) - now_mono)
            if remaining > 0.0:
                depleted_entries.append({"model_id": str(model_id), "remaining_seconds": round(remaining, 2)})
        emergency_fn = getattr(STAGE_RUNNER, "_get_emergency_fallback_models", None)
        emergency_models = list(emergency_fn()) if callable(emergency_fn) else []
        ttl_seconds = float(getattr(STAGE_RUNNER, "BILLING_DEPLETION_TTL_S", 900.0))
        return 200, {
            "status": "ok",
            "read_only": True,
            "depleted_models": depleted_entries,
            "active_count": len(depleted_entries),
            "ttl_seconds": ttl_seconds,
            "emergency_fallback_models": emergency_models,
        }

    if method == "POST" and clean_path in ("/v2/provider-circuit-status", "/v2/provider-circuit-status/probe"):
        selfcheck_report: dict[str, Any] | None = None
        if clean_path == "/v2/provider-circuit-status/probe":
            run_probes_opt_in = payload.get("confirm_paid_probe", True) is not False
        else:
            run_probes_opt_in = (
                payload.get("confirm_paid_probe") is True
                or payload.get("run_live_probes") is True
                or payload.get("run_live_probe") is True
                or payload.get("run_probes") is True
            )
            if not run_probes_opt_in:
                return 400, {
                    "status": "error",
                    "error": "Explicit opt-in (`confirm_paid_probe=True`) is required to run paid provider probes.",
                }
        if run_probes_opt_in:
            probe_fn = getattr(STAGE_RUNNER, "run_provider_selfcheck", None)
            if callable(probe_fn):
                selfcheck_report = probe_fn()
        now_mono = time.monotonic()
        depleted_map = getattr(STAGE_RUNNER, "_DEPLETED_MODELS_UNTIL", {}) or {}
        depleted_entries = []
        for model_id, until_ts in sorted(depleted_map.items()):
            remaining = max(0.0, float(until_ts) - now_mono)
            if remaining > 0.0:
                depleted_entries.append({"model_id": str(model_id), "remaining_seconds": round(remaining, 2)})
        emergency_fn = getattr(STAGE_RUNNER, "_get_emergency_fallback_models", None)
        emergency_models = list(emergency_fn()) if callable(emergency_fn) else []
        ttl_seconds = float(getattr(STAGE_RUNNER, "BILLING_DEPLETION_TTL_S", 900.0))
        resp_circuit: dict[str, Any] = {
            "status": "ok",
            "depleted_models": depleted_entries,
            "active_count": len(depleted_entries),
            "ttl_seconds": ttl_seconds,
            "emergency_fallback_models": emergency_models,
        }
        if selfcheck_report is not None:
            resp_circuit["selfcheck"] = selfcheck_report
        return 200, resp_circuit

    if method == "GET" and clean_path == "/v2/system-readiness":
        bundle = STAGE_RUNNER.load_enterprise_bundle()
        routing = bundle.get("routing") or {}
        all_fields = bundle.get("fields") or []
        active_fields = [f for f in all_fields if f.get("is_active", True)]
        retired_fields = [f for f in all_fields if not f.get("is_active", True)]
        providers_count = len(routing.get("providers") or {})
        audit = _audit_column_wiring(include_columns=False)
        now_mono = time.monotonic()
        depleted_map = getattr(STAGE_RUNNER, "_DEPLETED_MODELS_UNTIL", {}) or {}
        depleted_active = [
            {"model_id": str(mid), "remaining_seconds": round(max(0.0, float(ts) - now_mono), 2)}
            for mid, ts in sorted(depleted_map.items())
            if float(ts) > now_mono
        ]
        emergency_fn = getattr(STAGE_RUNNER, "_get_emergency_fallback_models", None)
        evolver = _try_load_sibling("wf2_prompt_evolver", "dynamic_prompt_evolver.py")
        ledger_summary: dict[str, Any] = {"status": "unavailable", "total_cycles": 0}
        if evolver is not None and hasattr(evolver, "get_evolution_ledger_summary"):
            try:
                ledger_summary = evolver.get_evolution_ledger_summary(max_recent=5)
            except Exception as exc:
                ledger_summary = {"status": "error", "error": f"{type(exc).__name__}: {exc}", "total_cycles": 0}
        wiring_ok = bool(audit.get("audit_passed"))
        return 200, {
            "status": "ok",
            "architecture_version": "4.8",
            "readiness_band": "PRODUCTION_READY" if wiring_ok else "DEGRADED",
            "active_columns": len(active_fields),
            "retired_columns": len(retired_fields),
            "endpoint_count": 36,
            "providers_count": providers_count,
            "schema_coverage_ratio": round(
                sum(1 for f in active_fields if isinstance(f.get("value_json_schema"), dict)) / max(1, len(active_fields)),
                4,
            ),
            "wiring_audit_passed": wiring_ok,
            "circuit_breaker": {
                "active_depleted_count": len(depleted_active),
                "depleted_models": depleted_active,
                "emergency_fallback_models": list(emergency_fn()) if callable(emergency_fn) else [],
            },
            "self_improve_ledger": {
                "status": ledger_summary.get("status"),
                "source": ledger_summary.get("source"),
                "total_cycles": ledger_summary.get("total_cycles", 0),
                "latest_cycle": ledger_summary.get("latest_cycle"),
            },
        }

    if method == "GET" and clean_path == "/v2/excel-template":
        fmt = str(query.get("format") or "").strip().lower()
        if fmt == "xlsx_base64":
            import base64
            excel_mod = _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py")
            if excel_mod is None or not hasattr(excel_mod, "generate_blank_excel_template_xlsx_bytes"):
                return 503, {"error": "excel_batch_runner.generate_blank_excel_template_xlsx_bytes is not available"}
            raw_xlsx = excel_mod.generate_blank_excel_template_xlsx_bytes(include_structural_guide_row=True)
            b64 = base64.b64encode(raw_xlsx).decode("ascii")
            return 200, {
                "status": "ok",
                "format": "xlsx_base64",
                "filename": "waterfall_v3_master_intake_63col.xlsx",
                "column_count": 63,
                "xlsx_base64": b64,
                "byte_length": len(raw_xlsx),
            }
        spec_path = STAGE_RUNNER.DATA_DIR / "excel_intake_template_spec_v2.json"
        csv_path = STAGE_RUNNER.DATA_DIR / "waterfall_v2_excel_master_template.csv"
        spec_obj = json.loads(spec_path.read_text(encoding="utf-8")) if spec_path.exists() else {}
        resp_tpl: dict[str, Any] = {
            "status": "ok",
            "template_spec": spec_obj,
        }
        if str(query.get("include_csv", "true")).lower() in ("1", "true", "yes") and csv_path.exists():
            resp_tpl["csv_header_and_skeleton"] = csv_path.read_text(encoding="utf-8-sig")
        return 200, resp_tpl

    if method == "POST" and clean_path == "/v2/parse-excel-intake":
        if isinstance(payload.get("csv_text"), str) and payload["csv_text"].strip():
            rows = STAGE_RUNNER.parse_excel_csv_rows(payload["csv_text"])
        elif payload.get("excel_row") is not None:
            rows = [STAGE_RUNNER.parse_excel_intake_row(payload["excel_row"])]
        elif payload.get("excel_base_brief") is not None:
            rows = [STAGE_RUNNER.parse_excel_intake_row(payload["excel_base_brief"])]
        else:
            rows = [STAGE_RUNNER.parse_excel_intake_row(payload)]

        preview_skeleton = None
        if rows:
            r0 = rows[0]
            bundle = STAGE_RUNNER.load_enterprise_bundle()
            sample_fdef = bundle["fields_by_id"].get("L4-901") or bundle["fields"][0]
            st_prev = STAGE_RUNNER.init_pipeline_state(
                content_type=r0["content_type"],
                keyword=r0["keyword"],
                location=r0["location"],
                topic=r0["topic"],
                desired_outcome=r0["desired_outcome"],
                source_text=r0["source_text"],
                site_description=r0["site_description"],
                excel_base_brief=r0["excel_base_brief"],
                initial_inputs=r0.get("initial_inputs"),
            )
            c_id, c_name = STAGE_RUNNER._state_context_maps(st_prev)
            preview_skeleton = {
                "sample_field_id": sample_fdef["field_id"],
                "hydrated_system_instruction": STAGE_RUNNER.render_system_instruction(sample_fdef, c_name, c_id),
                "hydrated_dynamic_prompt": STAGE_RUNNER.render_dynamic_prompt(sample_fdef, c_name, c_id),
            }
        return 200, {
            "status": "ok",
            "parsed_row_count": len(rows),
            "rows": rows,
            "skeleton_hydration_preview": preview_skeleton,
        }

    if method == "GET" and clean_path == "/v2/model-leaderboard":
        dry_q = str(query.get("dry_run", "")).lower() in ("1", "true", "yes")
        policy = STAGE_RUNNER.refresh_adaptive_routing_policy(dry_run=dry_q, force=bool(query.get("refresh")))
        if policy is None:
            return 500, {"error": "Langfuse model optimizer unavailable"}
        return 200, {
            "status": "ok",
            "policy_version": policy.get("policy_version"),
            "generated_at": policy.get("generated_at"),
            "telemetry_window": policy.get("telemetry_window"),
            "model_leaderboard": policy.get("model_leaderboard"),
            "alias_leaderboards": policy.get("alias_leaderboards"),
            "media_and_video_routing": policy.get("media_and_video_routing"),
        }

    if method == "POST" and clean_path == "/v2/optimize-routing":
        dry_run = bool(payload.get("dry_run", False))
        persist = bool(payload.get("persist", not dry_run))
        selfcheck_opt: dict[str, Any] | None = None
        if bool(
            payload.get("run_live_probes") is True
            or payload.get("run_live_probe") is True
            or payload.get("run_selfcheck", False)
            or payload.get("run_probes", False)
            or payload.get("probe_providers", False)
        ):
            probe_fn = getattr(STAGE_RUNNER, "run_provider_selfcheck", None)
            if callable(probe_fn):
                try:
                    selfcheck_opt = probe_fn()
                except Exception as exc:
                    selfcheck_opt = {"status": "error", "error": str(exc)}
        policy = STAGE_RUNNER.refresh_adaptive_routing_policy(
            dry_run=dry_run,
            persist_to_langfuse=persist,
            force=True,
        )
        if policy is None:
            return 500, {"error": "Langfuse model optimizer unavailable"}
        return 200, {
            "status": "ok",
            "policy_version": policy.get("policy_version"),
            "generated_at": policy.get("generated_at"),
            "telemetry_window": policy.get("telemetry_window"),
            "model_leaderboard": policy.get("model_leaderboard"),
            "media_and_video_routing": policy.get("media_and_video_routing"),
            "langfuse_policy_persisted": policy.get("langfuse_policy_persisted"),
            "provider_selfcheck": selfcheck_opt,
            "sample_field_overrides": dict(list((policy.get("field_overrides") or {}).items())[:15]),
        }

    if method == "POST" and clean_path == "/v2/run-stage":
        try:
            stage_level = _parse_stage_level(payload.get("stage_level", 1))
            intake = _intake(payload)
            max_repair_attempts = int(payload.get("max_repair_attempts", 2))
        except (TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        content_type = intake["content_type"]
        dry_run = bool(payload.get("dry_run", True))
        fill_all_val = bool(payload.get("fill_all_columns", False)) if "fill_all_columns" in payload else None
        formula_mode_val = payload.get("formula_mode") if "formula_mode" in payload else None
        auto_crawl_val = bool(payload.get("auto_crawl_site", False))
        state = payload.get("state") or STAGE_RUNNER.init_pipeline_state(
            content_type=content_type,
            keyword=intake["keyword"],
            location=intake["location"],
            analysis_date=str(payload.get("analysis_date") or date.today().isoformat()),
            topic=intake["topic"],
            desired_outcome=intake["desired_outcome"],
            source_text=intake["source_text"],
            site_description=intake["site_description"],
            excel_base_brief=intake.get("excel_base_brief"),
            initial_inputs=intake.get("initial_inputs"),
            webpage_kind=intake.get("webpage_kind", ""),
            fill_all_columns=bool(fill_all_val),
            formula_mode=formula_mode_val,
            auto_crawl_site=auto_crawl_val,
        )
        try:
            res = STAGE_RUNNER.run_stage(
                stage_level,
                state,
                content_type=content_type,
                dry_run=dry_run,
                use_batching=intake["use_batching"],
                batch_size=intake["batch_size"],
                use_council_deliberation=intake["use_council_deliberation"],
                use_adaptive_routing=intake["use_adaptive_routing"],
                strict_hard_fail=intake["strict_hard_fail"],
                max_workers=payload.get("max_workers"),
                max_repair_attempts=max_repair_attempts,
                field_ids=payload.get("field_ids"),
                skip_completed=bool(payload.get("skip_completed", False)),
                strict_research_gate=payload.get("strict_research_gate"),
                enforce_research_gate=payload.get("enforce_research_gate"),
                enforce_evidence_gate=payload.get("enforce_evidence_gate"),
                fill_all_columns=fill_all_val,
                formula_mode=formula_mode_val,
                webpage_kind=intake.get("webpage_kind", ""),
                auto_crawl_site=auto_crawl_val,
            )
        except ValueError as exc:
            return 400, {"error": str(exc)}
        if stage_level == 7:
            score_payload = {
                "content_type": content_type,
                "keyword": res["state"].get("keyword", ""),
                "location": res["state"].get("location", ""),
                "fields": res["state"].get("fields", {}),
                "stage_reports": list(res["state"].get("stage_reports", {}).values()),
            }
            res["masterpiece_score"] = MASTERPIECE_MOD.score_pipeline_output(score_payload)
            res["state"]["masterpiece_score"] = res["masterpiece_score"]
        return 200, res

    if method == "POST" and clean_path == "/v2/run-pipeline":
        try:
            intake = _intake(payload)
            defer_media_val = bool(payload.get("defer_media", False))
            fill_all_val = bool(payload.get("fill_all_columns", not defer_media_val))
            res = STAGE_RUNNER.run_pipeline(
                **intake,
                analysis_date=payload.get("analysis_date"),
                start_stage=int(payload.get("start_stage", 1)),
                end_stage=int(payload.get("end_stage", 7)),
                dry_run=bool(payload.get("dry_run", True)),
                max_workers=payload.get("max_workers"),
                max_repair_attempts=int(payload.get("max_repair_attempts", 2)),
                defer_media=defer_media_val,
                media_only=bool(payload.get("media_only", False)),
                prior_fields=payload.get("prior_fields") if isinstance(payload.get("prior_fields"), dict) else None,
                strict_research_gate=payload.get("strict_research_gate"),
                enforce_research_gate=payload.get("enforce_research_gate"),
                enforce_evidence_gate=payload.get("enforce_evidence_gate"),
                fill_all_columns=fill_all_val,
                formula_mode=payload.get("formula_mode"),
                auto_crawl_site=bool(payload.get("auto_crawl_site", False)),
            )
        except (TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        return 200, res

    if method == "POST" and clean_path == "/v2/approve-prompts":
        fn = APPROVAL_RUNNER.run_prompt_approval_batch
        approve_kwargs: dict[str, Any] = {
            "field_id": payload.get("field_id"),
            "stage_level": payload.get("stage_level"),
            "limit": payload.get("limit"),
            "dry_run": bool(payload.get("dry_run", True)),
        }
        try:
            sig = inspect.signature(fn)
            if "skip_deterministic_tools" in payload and "skip_deterministic_tools" in sig.parameters:
                approve_kwargs["skip_deterministic_tools"] = bool(payload["skip_deterministic_tools"])
            if "max_column_workers" in payload and "max_column_workers" in sig.parameters and payload["max_column_workers"] is not None:
                approve_kwargs["max_column_workers"] = int(payload["max_column_workers"])
            if "field_ids" in payload and "field_ids" in sig.parameters:
                approve_kwargs["field_ids"] = payload["field_ids"]
        except (TypeError, ValueError):
            pass
        res = fn(**approve_kwargs)
        return 200, res

    if method == "POST" and clean_path == "/v2/assemble-deliverable":
        source = payload.get("pipeline_result") or payload.get("state")
        if not isinstance(source, dict) or not source:
            return 400, {"error": "Body must include a non-empty `pipeline_result` or `state` object."}
        try:
            summary, deliverables, gcs_upload = _assemble_response(source, payload, bool(payload.get("upload_gcs", False)))
        except ValueError as exc:
            return 400, {"error": str(exc)}
        return 200, {
            "status": "ok",
            "summary": summary,
            "deliverables": deliverables,
            "gcs_upload": gcs_upload,
        }

    if method == "POST" and clean_path == "/v2/generate-masterpiece":
        try:
            intake = _intake(payload)
            content_type = intake["content_type"]
            defer_media_val = bool(payload.get("defer_media", False))
            fill_all_val = bool(payload.get("fill_all_columns", not defer_media_val))
            res = STAGE_RUNNER.run_pipeline(
                **intake,
                analysis_date=payload.get("analysis_date"),
                start_stage=int(payload.get("start_stage", 1)),
                end_stage=int(payload.get("end_stage", 7)),
                dry_run=bool(payload.get("dry_run", True)),
                max_workers=payload.get("max_workers"),
                max_repair_attempts=int(payload.get("max_repair_attempts", 2)),
                defer_media=defer_media_val,
                media_only=bool(payload.get("media_only", False)),
                prior_fields=payload.get("prior_fields") if isinstance(payload.get("prior_fields"), dict) else None,
                strict_research_gate=payload.get("strict_research_gate"),
                enforce_research_gate=payload.get("enforce_research_gate"),
                enforce_evidence_gate=payload.get("enforce_evidence_gate"),
                fill_all_columns=fill_all_val,
                formula_mode=payload.get("formula_mode"),
                auto_crawl_site=bool(payload.get("auto_crawl_site", False)),
            )
        except (TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        if not isinstance(res.get("masterpiece_score"), dict):
            res["masterpiece_score"] = MASTERPIECE_MOD.score_pipeline_output(
                {
                    "content_type": content_type,
                    "keyword": res.get("keyword", ""),
                    "location": res.get("location", ""),
                    "fields": res.get("fields", {}),
                    "stage_reports": list(res.get("stage_reports", {}).values())
                    if isinstance(res.get("stage_reports"), dict)
                    else res.get("stage_reports", []),
                }
            )
        summary, deliverables, gcs_upload = _assemble_response(res, payload, bool(payload.get("upload_gcs", False)))
        bundle_active = [f for f in STAGE_RUNNER.load_enterprise_bundle()["fields"] if f.get("is_active", True)]
        fields_map = res.get("fields") if isinstance(res.get("fields"), dict) else {}
        empty_col_ids = [
            str(f["field_id"])
            for f in bundle_active
            if fields_map.get(f["field_id"]) in (None, "", [], {})
        ]
        out: dict[str, Any] = {
            "status": "ok",
            "pipeline_status": res.get("status"),
            "masterpiece_score": res["masterpiece_score"],
            "column_fill_summary": {
                "active_columns": len(bundle_active),
                "filled_columns": len(bundle_active) - len(empty_col_ids),
                "empty_column_ids": empty_col_ids,
                "webpage_kind": res.get("webpage_kind", intake.get("webpage_kind", content_type)),
            },
            "summary": summary,
            "deliverables": deliverables,
            "gcs_upload": gcs_upload,
        }
        if bool(payload.get("include_excel_export", False)):
            excel_mod = _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py")
            if excel_mod is not None and hasattr(excel_mod, "build_single_row_excel_export"):
                out["excel_export"] = excel_mod.build_single_row_excel_export(res, intake=intake)
        if payload.get("include_pipeline_result", True):
            out["pipeline_result"] = res
        return 200, out

    if method == "POST" and clean_path == "/v2/run-excel-batch":
        mod = _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py")
        if mod is None:
            return 503, {"error": "excel_batch_runner.py is not available"}
        csv_text = payload.get("csv_text")
        xlsx_base64 = payload.get("xlsx_base64")
        rows_arg = payload.get("rows")
        if not csv_text and not xlsx_base64 and not rows_arg:
            return 400, {"error": "Body must include at least one of `csv_text`, `xlsx_base64`, or `rows`."}
        try:
            batch_kwargs: dict[str, Any] = {
                "csv_text": csv_text,
                "xlsx_base64": xlsx_base64,
                "rows": rows_arg,
                "dry_run": bool(payload.get("dry_run", True)),
                "start_stage": int(payload.get("start_stage", 1)),
                "end_stage": int(payload.get("end_stage", 7)),
                "max_rows": int(payload.get("max_rows", 25)),
            }
            try:
                sig = inspect.signature(mod.run_excel_batch)
                if "compile_deliverables_per_row" in payload and "compile_deliverables_per_row" in sig.parameters:
                    batch_kwargs["compile_deliverables_per_row"] = bool(payload["compile_deliverables_per_row"])
                if "site_base_url" in payload and "site_base_url" in sig.parameters:
                    batch_kwargs["site_base_url"] = payload["site_base_url"]
                if "upload_gcs" in payload and "upload_gcs" in sig.parameters:
                    batch_kwargs["upload_gcs"] = bool(payload["upload_gcs"])
                if "gcs_bucket" in payload and "gcs_bucket" in sig.parameters:
                    batch_kwargs["gcs_bucket"] = payload["gcs_bucket"]
                if "gcs_prefix" in payload and "gcs_prefix" in sig.parameters:
                    batch_kwargs["gcs_prefix"] = payload["gcs_prefix"]
                if "defer_media" in payload and "defer_media" in sig.parameters:
                    batch_kwargs["defer_media"] = bool(payload["defer_media"])
                if "media_only" in payload and "media_only" in sig.parameters:
                    batch_kwargs["media_only"] = bool(payload["media_only"])
                if "fill_all_columns" in sig.parameters:
                    batch_kwargs["fill_all_columns"] = bool(payload.get("fill_all_columns", True))
                for opt_key in ("formula_mode", "strict_research_gate", "enforce_evidence_gate", "auto_crawl_site"):
                    if opt_key in payload and opt_key in sig.parameters:
                        batch_kwargs[opt_key] = payload[opt_key]
            except (TypeError, ValueError):
                pass
            res = mod.run_excel_batch(**batch_kwargs)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        return 200, res

    if method == "POST" and clean_path == "/v2/evolve-skeletons":
        mod = _try_load_sibling("wf2_prompt_evolver", "dynamic_prompt_evolver.py")
        if mod is None:
            return 503, {"error": "dynamic_prompt_evolver.py is not available"}
        fn = mod.run_skeleton_evolution_cycle
        kwargs: dict[str, Any] = {
            "field_ids": payload.get("field_ids"),
            "limit": int(payload.get("limit", 5)),
            "dry_run": bool(payload.get("dry_run", True)),
            "persist_to_langfuse": bool(payload.get("persist_to_langfuse", False)),
        }
        try:
            sig = inspect.signature(fn)
            for opt_key in ("observations", "scores"):
                if opt_key in payload and opt_key in sig.parameters:
                    kwargs[opt_key] = payload[opt_key]
        except (TypeError, ValueError):
            pass
        try:
            res = fn(**kwargs)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        if isinstance(res, dict) and "status" not in res:
            res = {"status": "ok", **res}
        return 200, res

    if method == "POST" and clean_path == "/v2/validate-media-pack":
        mod = _try_load_sibling("wf2_multimodal_validator", "multimodal_production_validator.py")
        if mod is None:
            return 503, {"error": "multimodal_production_validator.py is not available"}
        fields_by_id = payload.get("fields_by_id") or payload.get("fields") or payload.get("media_and_voice_production_pack")
        if not isinstance(fields_by_id, dict):
            src = payload.get("pipeline_result") or payload.get("state")
            if isinstance(src, dict):
                fields_by_id = src.get("fields") or (src.get("state") or {}).get("fields")
            elif isinstance(payload.get("assets"), dict):
                fields_by_id = payload
        if not isinstance(fields_by_id, dict) or not fields_by_id:
            return 400, {
                "error": "Body must include a non-empty `fields_by_id`, `fields`, `media_and_voice_production_pack`, `pipeline_result`, or `state`."
            }
        site_dna = payload.get("site_dna")
        if site_dna is None and isinstance(fields_by_id.get("L1-905"), dict):
            site_dna = fields_by_id.get("L1-905")
        try:
            res = mod.validate_multimodal_pack(fields_by_id, site_dna=site_dna)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        if isinstance(res, dict) and "status" not in res:
            res = {"status": "ok", **res}
        return 200, res

    if method == "POST" and clean_path == "/v2/compile-render-jobs":
        mod = _try_load_sibling("wf2_fish_audio_compiler", "fish_audio_pack_compiler.py")
        if mod is None:
            return 503, {"error": "fish_audio_pack_compiler.py is not available"}
        fields_by_id = payload.get("fields_by_id") or payload.get("fields") or payload.get("media_and_voice_production_pack")
        if not isinstance(fields_by_id, dict):
            src = payload.get("pipeline_result") or payload.get("state")
            if isinstance(src, dict):
                fields_by_id = src.get("fields") or (src.get("state") or {}).get("fields")
            elif isinstance(payload.get("assets"), dict):
                fields_by_id = payload
        if not isinstance(fields_by_id, dict) or not fields_by_id:
            return 400, {
                "error": "Body must include a non-empty `fields_by_id`, `fields`, `media_and_voice_production_pack`, `pipeline_result`, or `state`."
            }
        routing_cfg = payload.get("routing_config")
        if routing_cfg is None:
            routing_cfg = STAGE_RUNNER.load_enterprise_bundle().get("routing")
        try:
            res = mod.compile_multimodal_render_jobs(fields_by_id, routing_config=routing_cfg)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        if isinstance(res, dict) and "status" not in res:
            res = {"status": "ok", **res}
        return 200, res

    if method == "POST" and clean_path == "/v2/scheduled-self-improve":
        mod = _try_load_sibling("wf2_prompt_evolver", "dynamic_prompt_evolver.py")
        if mod is None or not hasattr(mod, "run_scheduled_self_improvement_cycle"):
            return 503, {"error": "dynamic_prompt_evolver.run_scheduled_self_improvement_cycle is not available"}
        fn = mod.run_scheduled_self_improvement_cycle
        dry_run_val = bool(payload.get("dry_run", False))
        sched_kwargs: dict[str, Any] = {
            "dry_run": dry_run_val,
            "max_evolutions": int(payload.get("max_evolutions", 3)),
            "persist_to_langfuse": bool(payload.get("persist_to_langfuse", not dry_run_val)),
        }
        try:
            sig = inspect.signature(fn)
            for opt_key in ("field_ids", "observations", "scores", "quality_threshold", "masterpiece_threshold"):
                if opt_key in payload and opt_key in sig.parameters:
                    sched_kwargs[opt_key] = payload[opt_key]
        except (TypeError, ValueError):
            pass
        try:
            res = fn(**sched_kwargs)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        if isinstance(res, dict) and "status" not in res:
            res = {"status": "ok", **res}
        return 200, res

    if method == "POST" and clean_path == "/v2/langfuse/experiments/run":
        exp_mod = _try_load_sibling("wf2_langfuse_exp", "langfuse_experiment_runner.py")
        if exp_mod is None or not hasattr(exp_mod, "run_langfuse_step_turn_experiment"):
            return 503, {"error": "langfuse_experiment_runner.py is not available"}
        try:
            runs_raw = payload.get("runs_per_arm", 2)
            if isinstance(runs_raw, bool):
                raise ValueError("runs_per_arm must be a positive integer.")
            runs_per_arm = int(runs_raw)
            if runs_per_arm < 1:
                raise ValueError(f"runs_per_arm must be >= 1, got {runs_per_arm}.")

            raw_turns = payload.get("turn_types")
            norm_turns: list[str] | None = None
            if raw_turns is not None:
                if not isinstance(raw_turns, list):
                    raise ValueError("turn_types must be a list of strings.")
                supported = set(getattr(exp_mod, "SUPPORTED_TURN_TYPES", ()))
                norm_fn = getattr(exp_mod, "_normalize_turn_type", lambda x: str(x or "").strip())
                norm_turns = []
                for t in raw_turns:
                    nt = norm_fn(str(t or ""))
                    if not nt or (supported and nt not in supported):
                        raise ValueError(f"Unsupported turn_type: {t!r}.")
                    if nt not in norm_turns:
                        norm_turns.append(nt)

            raw_models = payload.get("models")
            if raw_models is not None:
                if not isinstance(raw_models, list):
                    raise ValueError("models must be a list of strings.")
                is_proh = getattr(exp_mod, "_is_prohibited_model", lambda _m: False)
                if raw_models and all(is_proh(str(m or "")) for m in raw_models):
                    raise ValueError("All requested models are prohibited SFT models.")

            dry_run_val = bool(payload.get("dry_run", True))
            raw_max_fields = payload.get("max_fields")
            raw_max_models = payload.get("max_models")
            res = exp_mod.run_langfuse_step_turn_experiment(
                field_ids=payload.get("field_ids"),
                stage_levels=payload.get("stage_levels"),
                turn_types=norm_turns,
                models=raw_models,
                variant_names=payload.get("variant_names"),
                runs_per_arm=runs_per_arm,
                max_fields=int(raw_max_fields) if raw_max_fields is not None else None,
                max_models=int(raw_max_models) if raw_max_models is not None else None,
                content_type=str(payload.get("content_type") or "informational_blog"),
                scenarios=payload.get("scenarios") if isinstance(payload.get("scenarios"), list) else None,
                dry_run=dry_run_val,
                promote_winners=bool(payload.get("promote_winners", False)),
                persist_to_langfuse=bool(payload.get("persist_to_langfuse", True)),
                persist_to_gcs=payload.get("persist_to_gcs"),
                gcs_bucket=payload.get("gcs_bucket"),
                gcs_prefix=payload.get("gcs_prefix"),
                timeout_s=int(payload.get("timeout_s", 90)),
                experiment_id=payload.get("experiment_id"),
            )
        except (TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        return 200, res

    if method == "GET" and clean_path == "/v2/langfuse/experiments/compare":
        exp_mod = _try_load_sibling("wf2_langfuse_exp", "langfuse_experiment_runner.py")
        if exp_mod is None or not hasattr(exp_mod, "get_experiment_comparison_summary"):
            return 503, {"error": "langfuse_experiment_runner.py is not available"}
        try:
            max_recent = int(query.get("max_recent") or 10)
        except (TypeError, ValueError):
            max_recent = 10
        res = exp_mod.get_experiment_comparison_summary(
            experiment_id=query.get("experiment_id") or None,
            field_id=query.get("field_id") or None,
            turn_type=query.get("turn_type") or None,
            max_recent=max_recent,
            gcs_bucket=query.get("gcs_bucket") or None,
            gcs_prefix=query.get("gcs_prefix") or None,
        )
        return 200, res

    if method == "POST" and clean_path == "/v2/jobs/start":
        mode = str(payload.get("mode") or "masterpiece").strip().lower()
        if mode not in ("masterpiece", "excel_batch"):
            return 400, {"error": f"Unsupported mode {mode!r}; expected 'masterpiece' or 'excel_batch'."}
        job_id = str(payload.get("job_id") or f"wfjob-{uuid.uuid4().hex[:12]}").strip()
        if not _validate_job_id(job_id):
            return 400, {"error": f"Invalid `job_id`: {job_id!r}."}
        run_sync = bool(payload.get("run_synchronously", True))
        bucket = _gcs_bucket(payload)
        persist_gcs = bool(
            payload.get(
                "persist_gcs",
                bool(payload.get("upload_gcs", False))
                or bool(os.getenv("K_SERVICE"))
                or (_LOCAL_STATE_STORE is not None),
            )
        )
        rec: dict[str, Any] = {
            "job_id": job_id,
            "mode": mode,
            "status": "QUEUED",
            "created_at": _utc_now_iso(),
            "updated_at": _utc_now_iso(),
            "completed_stages": [],
            "completed_columns": 0,
            "total_columns": 0,
            "gcs_bucket": bucket,
            "checkpoint_uri": f"gs://{bucket}/v3-jobs/{job_id}.json",
        }
        _persist_job_record(rec, persist_gcs=persist_gcs)
        if run_sync:
            final_rec = _execute_async_job(job_id, payload)
            return 200, {"status": "ok", "job_id": job_id, "job": final_rec}
        worker = threading.Thread(target=_execute_async_job, args=(job_id, dict(payload)), daemon=True)
        worker.start()
        return 202, {"status": "accepted", "job_id": job_id, "job": rec}

    if method == "POST" and clean_path == "/v2/jobs/run-wave":
        try:
            stage_level = _parse_stage_level(payload.get("stage_level", 1), allow_l_prefix=True)
        except (TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        checkpoint_uri = str(payload.get("checkpoint_uri") or "").strip()
        parsed_gs: tuple[str, str] | None = None
        if checkpoint_uri:
            parsed_gs = _parse_gs_uri(checkpoint_uri)
            if parsed_gs is None:
                return 400, {"error": f"Invalid checkpoint_uri: {checkpoint_uri!r}"}
        lock_ctx = _get_checkpoint_lock(checkpoint_uri) if checkpoint_uri else nullcontext()
        with lock_ctx:
            row_ctx = payload.get("row_context") or payload.get("state")
            expected_gen: int | str | None = None
            if not isinstance(row_ctx, dict) and parsed_gs is not None:
                _GCS_READ_LOCAL.last_meta = None
                try:
                    row_ctx = _read_json_from_gcs(parsed_gs[0], parsed_gs[1])
                except GCSReadError as exc:
                    return 503, {
                        "status": "error",
                        "error": "GCS_CHECKPOINT_READ_FAILED",
                        "message": str(exc),
                        "checkpoint_uri": checkpoint_uri,
                        "stage_level": stage_level,
                    }
                if row_ctx is not None and not isinstance(row_ctx, dict):
                    return 503, {
                        "status": "error",
                        "error": "GCS_CHECKPOINT_INVALID",
                        "message": "Checkpoint payload in GCS is not a JSON object.",
                        "checkpoint_uri": checkpoint_uri,
                        "stage_level": stage_level,
                    }
                meta = getattr(_GCS_READ_LOCAL, "last_meta", None) or {}
                if row_ctx is None:
                    expected_gen = meta.get("generation") if meta.get("generation") is not None else 0
                else:
                    expected_gen = meta.get("generation")
            try:
                intake = _intake(payload)
                max_repair_attempts = int(payload.get("max_repair_attempts", 2))
            except (TypeError, ValueError) as exc:
                return 400, {"error": str(exc)}
            content_type = str(
                (row_ctx.get("content_type") if isinstance(row_ctx, dict) else None) or intake["content_type"]
            )
            if not isinstance(row_ctx, dict):
                row_ctx = STAGE_RUNNER.init_pipeline_state(
                    content_type=content_type,
                    keyword=intake["keyword"],
                    location=intake["location"],
                    analysis_date=str(payload.get("analysis_date") or date.today().isoformat()),
                    topic=intake["topic"],
                    desired_outcome=intake["desired_outcome"],
                    source_text=intake["source_text"],
                    site_description=intake["site_description"],
                    excel_base_brief=intake.get("excel_base_brief"),
                    initial_inputs=intake.get("initial_inputs"),
                )
            defer_media_wave = bool(payload.get("defer_media", (row_ctx.get("defer_media") if isinstance(row_ctx, dict) else False)))
            media_only_wave = bool(payload.get("media_only", (row_ctx.get("media_only") if isinstance(row_ctx, dict) else False)))
            row_ctx["defer_media"] = defer_media_wave
            row_ctx["media_only"] = media_only_wave
            if defer_media_wave:
                row_ctx["media_status"] = "DEFERRED_TO_LATER_STAGE"
            elif media_only_wave:
                row_ctx["media_status"] = "MEDIA_ONLY_RENDER_PASS"
            prior_fields = dict(row_ctx.get("fields") or {}) if isinstance(row_ctx, dict) else {}
            prior_meta = dict(row_ctx.get("field_metadata") or {}) if isinstance(row_ctx, dict) else {}
            stage_res = STAGE_RUNNER.run_stage(
                stage_level,
                row_ctx,
                content_type=content_type,
                dry_run=bool(payload.get("dry_run", True)),
                use_batching=intake["use_batching"],
                batch_size=intake["batch_size"],
                use_council_deliberation=intake["use_council_deliberation"],
                use_adaptive_routing=intake["use_adaptive_routing"],
                strict_hard_fail=intake["strict_hard_fail"],
                max_workers=payload.get("max_workers"),
                max_repair_attempts=max_repair_attempts,
                field_ids=payload.get("field_ids"),
                skip_completed=bool(payload.get("skip_completed", True)),
            )
            updated_ctx = stage_res["state"]
            # Enforce strict monotonic union merge so a sub-wave never drops prior fields/metadata.
            merged_fields = dict(prior_fields)
            merged_fields.update(updated_ctx.get("fields") or {})
            updated_ctx["fields"] = merged_fields
            merged_meta = dict(prior_meta)
            merged_meta.update(updated_ctx.get("field_metadata") or {})
            updated_ctx["field_metadata"] = merged_meta
            updated_ctx["defer_media"] = defer_media_wave
            updated_ctx["media_only"] = media_only_wave
            if defer_media_wave:
                updated_ctx["media_status"] = "DEFERRED_TO_LATER_STAGE"
            elif media_only_wave:
                updated_ctx["media_status"] = "MEDIA_ONLY_RENDER_PASS"
            is_complete = bool(payload.get("final_wave")) or (stage_level >= 7 and not payload.get("field_ids"))
            next_stage = None if stage_level >= 7 else (
                "L6" if (defer_media_wave and stage_level == 4) else f"L{stage_level + 1}"
            )
            ms_wave: dict[str, Any] | None = None
            if is_complete:
                score_payload = {
                    "content_type": content_type,
                    "keyword": updated_ctx.get("keyword", ""),
                    "location": updated_ctx.get("location", ""),
                    "defer_media": defer_media_wave,
                    "media_only": media_only_wave,
                    "media_status": updated_ctx.get("media_status"),
                    "fields": updated_ctx.get("fields", {}),
                    "field_metadata": updated_ctx.get("field_metadata", {}),
                    "stage_reports": list((updated_ctx.get("stage_reports") or {}).values())
                    if isinstance(updated_ctx.get("stage_reports"), dict)
                    else (updated_ctx.get("stage_reports") or []),
                }
                ms_wave = MASTERPIECE_MOD.score_pipeline_output(score_payload)
                updated_ctx["masterpiece_score"] = ms_wave
                is_dry_wave = bool(payload.get("dry_run", True)) or bool(updated_ctx.get("dry_run", False))
                if not is_dry_wave:
                    try:
                        lf_mod = _try_load_sibling("wf2_langfuse_client", "langfuse_client_v2.py")
                        if lf_mod is not None and hasattr(lf_mod, "LangfuseClientV2"):
                            lfc = lf_mod.LangfuseClientV2(dry_run=False)
                            if lfc.configured:
                                tid = str(updated_ctx.get("trace_id") or updated_ctx.get("run_id") or "")
                                if tid:
                                    sub_sc = ms_wave.get("sub_scores") or {}
                                    lfc.record_score(tid, "masterpiece_composite_score", float(ms_wave.get("composite_score") or 0.0), comment=f"tier={ms_wave.get('tier')}")
                                    lfc.record_score(tid, "l6_readiness_score", float(sub_sc.get("l6_readiness_score") or 0.0))
                                    lfc.record_score(tid, "human_rhythm_score", float(sub_sc.get("human_rhythm_score") or 0.0))
                                    lfc.record_score(tid, "explanation_depth_score", float(sub_sc.get("explanation_depth_score") or 0.0))
                                flds = updated_ctx.get("fields") or {}
                                l6_diag = ((ms_wave.get("diagnostics") or {}).get("l6_deterministic_and_publish_readiness") or {})
                                l6_501_ok = bool(l6_diag.get("l6_501_quality_report_ok", False))
                                l6_502_pub = str((flds.get("L6-502") or {}).get("publish_status") or "") if isinstance(flds.get("L6-502"), dict) else ""
                                comp_val = float(ms_wave.get("composite_score") or 0.0)
                                is_gold_eligible = (
                                    comp_val >= 82.0
                                    and str(ms_wave.get("tier") or "") in ("MASTERPIECE", "PUBLICATION_READY")
                                    and not bool(ms_wave.get("missing_required_fields"))
                                    and l6_501_ok
                                    and l6_502_pub == "AWAITING_HUMAN_REVIEW"
                                )
                                if is_gold_eligible:
                                    job_id_val = str(payload.get("job_id") or updated_ctx.get("job_id") or "").strip()
                                    lfc.record_improvement_example(
                                        "waterfall_gold_runs_v1",
                                        {
                                            "job_id": job_id_val or None,
                                            "content_type": content_type,
                                            "keyword": updated_ctx.get("keyword"),
                                            "location": updated_ctx.get("location"),
                                            "topic": updated_ctx.get("topic"),
                                            "desired_outcome": updated_ctx.get("desired_outcome"),
                                            "site_description": updated_ctx.get("site_description"),
                                            "defer_media": defer_media_wave,
                                        },
                                        {
                                            "composite_score": comp_val,
                                            "tier": ms_wave.get("tier"),
                                            "missing_required_fields": ms_wave.get("missing_required_fields"),
                                            "sub_scores": ms_wave.get("sub_scores"),
                                            "completed_columns": len(flds),
                                            "L1-905": flds.get("L1-905"),
                                            "L4-301": flds.get("L4-301"),
                                            "L4-302": flds.get("L4-302"),
                                            "L4-303": flds.get("L4-303"),
                                            "L4-909": flds.get("L4-909"),
                                            "L6-501": flds.get("L6-501"),
                                            "L6-502_publish_status": l6_502_pub,
                                        },
                                        metadata={
                                            "job_id": job_id_val or None,
                                            "dry_run": False,
                                            "composite_score": comp_val,
                                            "tier": ms_wave.get("tier"),
                                            "l6_501_ok": l6_501_ok,
                                            "l6_502_publish_status": l6_502_pub,
                                            "checkpoint_uri": checkpoint_uri,
                                            "scoring_mode": ms_wave.get("scoring_mode"),
                                            "trace_id": tid,
                                        },
                                        source_trace_id=tid or None,
                                        item_id=f"gold-{job_id_val or tid}" if (job_id_val or tid) else None,
                                    )
                    except Exception:
                        pass

            checkpoint_saved = False
            checkpoint_write_status: str | None = None
            if parsed_gs is not None:
                wr = _write_json_to_gcs(
                    parsed_gs[0],
                    parsed_gs[1],
                    updated_ctx,
                    if_generation_match=expected_gen,
                )
                checkpoint_write_status = str(wr.get("status") or "") if isinstance(wr, dict) else ""
                if isinstance(wr, dict) and (
                    wr.get("precondition_failed")
                    or any(isinstance(o, dict) and o.get("http_status") == 412 for o in (wr.get("objects") or []))
                ):
                    return 409, {
                        "status": "error",
                        "error": "GCS_CHECKPOINT_CONFLICT",
                        "message": "Concurrent checkpoint write rejected by GCS generation precondition (HTTP 412).",
                        "checkpoint_uri": checkpoint_uri,
                        "checkpoint_saved": False,
                        "gcs_write": wr,
                    }
                if isinstance(wr, dict) and wr.get("status") in ("partial_failure", "error"):
                    return 503, {
                        "status": "error",
                        "error": "GCS_CHECKPOINT_WRITE_FAILED",
                        "message": "Failed to persist wave checkpoint to GCS.",
                        "checkpoint_uri": checkpoint_uri,
                        "checkpoint_saved": False,
                        "gcs_write": wr,
                    }
                checkpoint_saved = isinstance(wr, dict) and wr.get("status") == "uploaded"

            resp_wave: dict[str, Any] = {
                "status": "ok",
                "stage_level": stage_level,
                "stage": f"L{stage_level}",
                "next_stage": next_stage,
                "is_complete": is_complete,
                "stage_status": stage_res.get("status"),
                "completed_columns": len(updated_ctx.get("fields") or {}),
                "checkpoint_uri": checkpoint_uri or None,
                "checkpoint_saved": checkpoint_saved,
                "row_context": updated_ctx,
            }
            if checkpoint_write_status is not None:
                resp_wave["checkpoint_write_status"] = checkpoint_write_status
            if ms_wave is not None:
                resp_wave["masterpiece_score"] = ms_wave
            return 200, resp_wave

    if method == "POST" and clean_path == "/v2/compile-cms-pack":
        row_ctx = payload.get("row_context") or payload.get("pipeline_result") or payload.get("state")
        if not isinstance(row_ctx, dict) or not row_ctx:
            if isinstance(payload.get("fields"), dict) and payload["fields"]:
                row_ctx = payload
            else:
                return 400, {"error": "Body must include a non-empty `row_context`, `pipeline_result`, or `state` object."}
        targets = payload.get("targets")
        if targets is not None and not isinstance(targets, list):
            return 400, {"error": "`targets` must be a list of CMS target strings."}
        try:
            cms_pack = ASSEMBLE_MOD.compile_multi_cms_import_pack(
                row_ctx,
                assembled=payload.get("assembled"),
                targets=targets,
                site_base_url=payload.get("site_base_url"),
            )
        except ValueError as exc:
            return 400, {"error": str(exc)}
        return 200, {
            "status": "ok",
            "archetype_id": cms_pack.get("content_type"),
            "targets": cms_pack.get("targets"),
            "cms_import_pack": cms_pack,
        }

    if method == "POST" and clean_path == "/v2/build-interlinking-graph":
        excel_mod = _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py")
        if excel_mod is None or not hasattr(excel_mod, "build_cross_row_sibling_link_index"):
            return 503, {"error": "excel_batch_runner.build_cross_row_sibling_link_index is not available"}
        rows_arg = payload.get("rows")
        csv_text = payload.get("csv_text")
        xlsx_base64 = payload.get("xlsx_base64")
        if not rows_arg and not csv_text and not xlsx_base64:
            return 400, {"error": "Body must include at least one of `rows`, `csv_text`, or `xlsx_base64`."}
        try:
            parsed_rows = excel_mod.parse_uploaded_excel_payload(
                csv_text=csv_text,
                xlsx_base64=xlsx_base64,
                rows=rows_arg,
            )
            graph = excel_mod.build_cross_row_sibling_link_index(parsed_rows)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        return 200, {
            "status": "ok",
            "row_count": len(parsed_rows),
            "cross_row_interlinking_graph": graph,
        }

    if method == "POST" and clean_path == "/v2/compile-site-cluster":
        import xml.sax.saxutils as saxutils

        site_name = str(payload.get("site_name") or "Site Cluster").strip()
        base_url = str(payload.get("base_url") or "").strip().rstrip("/")
        if not base_url:
            return 400, {
                "error": "`base_url` is required; provide the real absolute http/https site origin (for example https://www.yourdomain.co.uk)."
            }
        parsed_base = urllib.parse.urlsplit(base_url)
        base_host = (parsed_base.hostname or "").rstrip(".").lower()
        placeholder_hosts = ("example.com", "example.org", "example.net")
        base_url_problem = ""
        if parsed_base.scheme.lower() not in ("http", "https") or not base_host:
            base_url_problem = "`base_url` must be an absolute http/https URL with a host."
        elif parsed_base.username or parsed_base.password or parsed_base.query or parsed_base.fragment:
            base_url_problem = "`base_url` must be a plain site origin/prefix without credentials, query, or fragment."
        elif any(base_host == h or base_host.endswith("." + h) for h in placeholder_hosts):
            base_url_problem = (
                f"`base_url` uses the placeholder host '{base_host}'; provide the real site origin."
            )
        elif re.search(r"\s", base_url):
            base_url_problem = "`base_url` must not contain whitespace."
        if base_url_problem:
            return 400, {"error": base_url_problem}
        pages = payload.get("pages")
        if not isinstance(pages, list) or not pages:
            return 400, {"error": "Body must include a non-empty `pages` list."}
        excel_mod = _try_load_sibling("wf2_excel_batch", "excel_batch_runner.py")
        if excel_mod is None or not hasattr(excel_mod, "build_cross_row_sibling_link_index"):
            return 503, {"error": "excel_batch_runner.build_cross_row_sibling_link_index is not available"}

        def _cluster_slug(raw: Any) -> str:
            """Use the same slug contract as build_cross_row_sibling_link_index (72-char cap)."""
            slug = re.sub(r"[^a-z0-9]+", "-", str(raw or "").strip().lower()).strip("-")
            return slug[:72] or "page"

        def _cluster_lastmod(raw: Any) -> str | None:
            """Return an ISO date for a supplied lastmod, None when absent, '' when malformed."""
            text = str(raw or "").strip()
            if not text:
                return None
            candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
            try:
                return datetime.fromisoformat(candidate).date().isoformat()
            except ValueError:
                return ""

        norm_rows: list[dict[str, Any]] = []
        meta_by_index: dict[int, dict[str, Any]] = {}
        slug_indexes: dict[str, list[int]] = {}
        for idx, pg in enumerate(pages, start=1):
            if not isinstance(pg, dict):
                return 400, {"error": f"pages[{idx}] must be a JSON object."}
            arch = str(pg.get("archetype_id") or pg.get("content_type") or "informational_blog").strip()
            kw = str(pg.get("primary_keyword") or pg.get("keyword") or "").strip()
            raw_target = str(pg.get("target_url_slug") or pg.get("slug") or kw).strip()
            slug = _cluster_slug(raw_target)
            slug_indexes.setdefault(slug, []).append(idx)
            title = str(pg.get("title") or kw or slug).strip()
            summary_txt = str(pg.get("summary") or f"{title} ({arch})").strip()
            ms = pg.get("masterpiece_score")
            raw_lastmod = pg.get("lastmod")
            if raw_lastmod is None:
                raw_lastmod = pg.get("last_modified")
            if raw_lastmod is None:
                raw_lastmod = pg.get("updated_at")
            lastmod = _cluster_lastmod(raw_lastmod)
            if lastmod == "":
                return 400, {
                    "error": f"pages[{idx}].lastmod must be an ISO-8601 date or datetime (YYYY-MM-DD)."
                }
            norm_rows.append(
                {
                    "content_type": arch,
                    "keyword": kw or title,
                    "target_url_slug": slug,
                }
            )
            meta_by_index[idx] = {
                "archetype_id": arch,
                "primary_keyword": kw or title,
                "target_url_slug": slug,
                "url": f"{base_url}/{slug}",
                "title": title,
                "summary": summary_txt,
                "lastmod": lastmod,
                "masterpiece_score": ms,
                "is_pillar": arch in ("landing_page_sales", "main_service_page"),
            }
        duplicates = {slug: idxs for slug, idxs in slug_indexes.items() if len(idxs) > 1}
        if duplicates:
            return 400, {
                "error": "Duplicate normalized target URLs; every page in a site cluster must have a unique target_url_slug.",
                "duplicates": [
                    {"slug": slug, "page_indexes": idxs}
                    for slug, idxs in sorted(duplicates.items())
                ],
            }

        graph = excel_mod.build_cross_row_sibling_link_index(norm_rows)
        nodes = graph.get("nodes") or []
        if len(nodes) != len(pages):
            return 500, {
                "error": "Site cluster graph did not preserve every page.",
                "page_count": len(pages),
                "node_count": len(nodes),
            }
        for node in nodes:
            try:
                row_index = int(node.get("row_index"))
            except (TypeError, ValueError):
                return 500, {"error": "Site cluster graph node is missing its row_index."}
            meta = meta_by_index.get(row_index)
            if meta is None:
                return 500, {
                    "error": f"Site cluster graph node has no page metadata (row_index={row_index})."
                }
            if str(node.get("slug") or "") != meta["target_url_slug"]:
                return 500, {
                    "error": "Site cluster graph slug drifted from the normalized target slug.",
                    "row_index": row_index,
                }

        # Standard sitemap.xml
        url_nodes: list[str] = []
        for node in nodes:
            meta = meta_by_index[int(node.get("row_index"))]
            loc = saxutils.escape(meta["url"])
            prio = "1.0" if meta["is_pillar"] else "0.8"
            lastmod_lines = (
                f"\n    <lastmod>{saxutils.escape(str(meta['lastmod']))}</lastmod>"
                if meta.get("lastmod")
                else ""
            )
            url_nodes.append(
                f"  <url>\n    <loc>{loc}</loc>{lastmod_lines}\n    <priority>{prio}</priority>\n  </url>"
            )
        sitemap_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(url_nodes)
            + "\n</urlset>\n"
        )

        # 2026 GEO llms.txt
        meta_list = [meta_by_index[i] for i in sorted(meta_by_index)]
        pillars = [m for m in meta_list if m["is_pillar"]]
        spokes = [m for m in meta_list if not m["is_pillar"]]
        llms_lines = [f"# {site_name}", "", f"> Canonical site cluster compiled from {len(meta_list)} pages.", ""]
        llms_lines.append("## Pillars")
        for m in pillars:
            llms_lines.append(f"- [{m['title']}]({m['url']}): {m['summary']}")
        if not pillars:
            llms_lines.append("- None")
        llms_lines += ["", "## Guides & Technical Deep Dives"]
        for m in spokes:
            llms_lines.append(f"- [{m['title']}]({m['url']}): {m['summary']}")
        if not spokes:
            llms_lines.append("- None")
        llms_txt = "\n".join(llms_lines) + "\n"

        # internal_link_patches grouped by source_slug
        internal_link_patches: dict[str, list[dict[str, Any]]] = {}
        for edge in graph.get("directed_edges") or []:
            src = str(edge.get("source_slug") or "")
            tgt = str(edge.get("target_slug") or "")
            if not src or not tgt:
                continue
            internal_link_patches.setdefault(src, []).append(
                {
                    "target_slug": tgt,
                    "target_url": f"{base_url}/{tgt}",
                    "anchor_text_hint": edge.get("anchor_text_hint") or tgt,
                    "link_relation": edge.get("link_relation") or "related",
                }
            )

        return 200, {
            "status": "ok",
            "site_name": site_name,
            "base_url": base_url,
            "page_count": len(meta_list),
            "cross_row_interlinking_graph": graph,
            "sitemap_xml": sitemap_xml,
            "llms_txt": llms_txt,
            "internal_link_patches": internal_link_patches,
        }

    if method == "POST" and clean_path == "/v2/compile-release-bundle":
        sc_code, sc_resp = dispatch_request("POST", "/v2/compile-site-cluster", payload)
        if sc_code != 200:
            return sc_code, sc_resp
        base_url = str(sc_resp.get("base_url") or "").rstrip("/")
        if not base_url:
            return 500, {"error": "Site cluster response did not include the validated base_url."}
        ai_bots = ("Googlebot", "OAI-SearchBot", "PerplexityBot", "ClaudeBot", "Google-Extended")
        robots_lines = ["User-agent: *", "Allow: /", ""]
        for bot in ai_bots:
            robots_lines += [f"User-agent: {bot}", "Allow: /", ""]
        robots_lines.append(f"Sitemap: {base_url}/sitemap.xml")
        robots_txt = "\n".join(robots_lines) + "\n"
        return 200, {
            **sc_resp,
            "release_version": "4.0",
            "robots_txt": robots_txt,
            "allowed_ai_bots": list(ai_bots),
        }

    if method == "POST" and clean_path == "/v2/compile-seo-head":
        html_head_tags = ASSEMBLE_MOD.compile_seo_head_tags(payload)
        tag_count = sum(1 for ln in html_head_tags.splitlines() if ln.strip().startswith("<"))
        return 200, {
            "status": "ok",
            "html_head_tags": html_head_tags,
            "tag_count": tag_count,
        }

    if method == "POST" and clean_path == "/v2/audit-html-seo":
        html_text = payload.get("html_text")
        if html_text is None and isinstance(payload.get("row_context"), dict):
            compiled = ASSEMBLE_MOD.compile_deliverables(payload["row_context"])
            html_text = (compiled.get("deliverables") or {}).get("masterpiece_page_ssr_html") or ""
        if not isinstance(html_text, str):
            return 400, {"error": "Provide 'html_text' string or 'row_context' dict"}
        audit = ASSEMBLE_MOD.audit_rendered_html_seo(html_text)
        return 200, {
            "status": "ok",
            "audit": audit,
        }

    if method == "POST" and clean_path == "/v2/audit-prose-quality":
        markdown_text = payload.get("markdown_text")
        if not isinstance(markdown_text, str):
            return 400, {"error": "Provide 'markdown_text' string"}
        primary_keyword = str(payload.get("primary_keyword") or "")
        audit = ASSEMBLE_MOD.audit_prose_readability_and_slop(markdown_text, primary_keyword)
        return 200, {
            "status": "ok",
            "audit": audit,
        }

    if method == "POST" and clean_path == "/v2/pre-publish-gate":
        html_text = payload.get("html_text")
        markdown_text = payload.get("markdown_text")
        if not isinstance(html_text, str) or not isinstance(markdown_text, str):
            return 400, {"error": "Provide 'html_text' and 'markdown_text' strings"}
        primary_keyword = str(payload.get("primary_keyword") or "")
        media_pack = payload.get("media_pack") if isinstance(payload.get("media_pack"), dict) else None
        raw_hr = payload.get("human_review") if isinstance(payload.get("human_review"), dict) else {}
        human_review: dict[str, Any] = dict(raw_hr)
        top_approval_id = str(payload.get("approval_id") or "").strip()
        top_target_ref = str(payload.get("target_ref") or "").strip()
        top_content_hash = str(payload.get("content_sha256") or payload.get("content_hash") or "").strip().lower()
        if top_approval_id and not human_review.get("approval_id"):
            human_review["approval_id"] = top_approval_id
        if top_target_ref and not human_review.get("target_ref"):
            human_review["target_ref"] = top_target_ref
        if top_content_hash and not (human_review.get("content_sha256") or human_review.get("content_hash")):
            human_review["content_sha256"] = top_content_hash

        approval_id = str(human_review.get("approval_id") or "").strip()
        target_ref = str(human_review.get("target_ref") or "").strip()
        content_hash = str(human_review.get("content_sha256") or human_review.get("content_hash") or "").strip().lower()
        ledger_env = os.getenv("WATERFALL_REQUIRE_LEDGER_APPROVAL", "").strip().lower() in ("1", "true", "yes")
        durable_env = os.getenv("WATERFALL_REQUIRE_DURABLE_LEDGER", "").strip().lower() in ("1", "true", "yes")
        strict_env = os.getenv("WATERFALL_STRICT_HUMAN_REVIEW", "").strip().lower() in ("1", "true", "yes")

        ledger: list[dict[str, Any]] = []
        hydrated_from_gcs = False
        gcs_bucket = _gcs_bucket(payload)
        ledger_obj = "v3-state/human_review_approvals.json"
        with _APPROVALS_LOCK:
            _GCS_READ_LOCAL.last_meta = None
            try:
                parsed_ledger = _read_json_from_gcs(gcs_bucket, ledger_obj, timeout=8.0)
            except GCSStateError as exc:
                allow_offline = (
                    bool(getattr(exc, "is_offline_metadata", False))
                    and not os.getenv("K_SERVICE")
                    and not os.getenv("GCP_ACCESS_TOKEN")
                    and not durable_env
                    and not ledger_env
                    and not payload.get("gcs_bucket")
                    and payload.get("require_ledger_approval") is not True
                    and payload.get("verify_ledger") is not True
                )
                if not allow_offline:
                    return 503, {
                        "status": "error",
                        "error": "GCS_LEDGER_READ_FAILED",
                        "message": str(exc),
                        "bucket": gcs_bucket,
                        "object": ledger_obj,
                    }
                ledger = [
                    rec
                    for rec in globals().setdefault("_HUMAN_REVIEW_APPROVALS", [])
                    if isinstance(rec, dict)
                ]
            else:
                hydrated_from_gcs = True
                if parsed_ledger is None:
                    ledger = []
                elif isinstance(parsed_ledger, list):
                    ledger = [rec for rec in parsed_ledger if isinstance(rec, dict)]
                    store = globals().setdefault("_HUMAN_REVIEW_APPROVALS", [])
                    store[:] = list(ledger)
                else:
                    return 503, {
                        "status": "error",
                        "error": "GCS_LEDGER_CORRUPT",
                        "message": "Human review approval ledger in GCS is not a JSON array.",
                        "bucket": gcs_bucket,
                        "object": ledger_obj,
                    }

        human_review_arg = dict(human_review) if human_review else None
        submitted_by = str(
            payload.get("submitted_by")
            or payload.get("requested_by")
            or payload.get("author")
            or payload.get("created_by")
            or human_review.get("submitted_by")
            or human_review.get("requested_by")
            or human_review.get("author")
            or ""
        ).strip()
        legacy_compat = bool(payload.get("legacy_compat", False))
        gate = ASSEMBLE_MOD.run_pre_publish_gate(
            html_text,
            markdown_text,
            primary_keyword,
            media_pack,
            human_review_arg,
            approval_ledger=list(ledger),
            target_ref=target_ref,
            content_sha256=content_hash,
            submitted_by=submitted_by,
            legacy_compat=legacy_compat,
            require_verified_approval=True,
        )
        return 200, {
            "status": "ok",
            "gate": gate,
        }

    if method == "POST" and clean_path == "/v2/validate-schema-graph":
        schema_input: Any = payload.get("schema_graph")
        if schema_input is None:
            schema_input = payload.get("html_text")
        if schema_input is None:
            return 400, {"error": "Provide 'schema_graph' (dict/list) or 'html_text' (string)"}
        validation = ASSEMBLE_MOD.validate_entity_schema_graph_2026(schema_input)
        return 200, {
            "status": "ok",
            "validation": validation,
        }

    if method == "GET" and clean_path == "/v2/published-artifacts":
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        raw_bucket = (qs.get("bucket", [""])[0] or "").strip()
        prefix = (qs.get("prefix", [""])[0] or "").strip()
        try:
            max_results = max(1, min(1000, int(qs.get("max_results", ["200"])[0])))
        except Exception:
            max_results = 200

        if _LOCAL_STATE_STORE is not None:
            return 200, _LOCAL_STATE_STORE.list_artifacts(
                bucket=raw_bucket or None,
                prefix=prefix,
                max_results=max_results,
                include_output=True,
            )

        bucket = (raw_bucket or os.getenv("GCS_ASSETS_BUCKET") or _default_assets_bucket()).strip()

        token = os.getenv("GCP_ACCESS_TOKEN", "").strip()
        if not token:
            try:
                tok_req = urllib.request.Request(
                    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                    headers={"Metadata-Flavor": "Google"},
                )
                with urllib.request.urlopen(tok_req, timeout=2.0) as tok_resp:
                    token = str(json.loads(tok_resp.read().decode("utf-8")).get("access_token") or "").strip()
            except Exception:
                token = ""

        if not token:
            return 200, {
                "status": "ok",
                "source": "offline_no_token",
                "bucket": bucket,
                "prefix": prefix,
                "total_objects": 0,
                "total_bytes": 0,
                "bundle_count": 0,
                "bundles": [],
                "artifacts": [],
            }

        api_params: dict[str, str] = {"maxResults": str(max_results)}
        if prefix:
            api_params["prefix"] = prefix
        api_url = (
            f"https://storage.googleapis.com/storage/v1/b/{urllib.parse.quote(bucket, safe='')}/o?"
            + urllib.parse.urlencode(api_params)
        )
        try:
            gcs_req = urllib.request.Request(api_url, headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(gcs_req, timeout=10.0) as gcs_resp:
                body = json.loads(gcs_resp.read().decode("utf-8"))
        except Exception as exc:
            return 200, {
                "status": "ok",
                "source": "gcs_error",
                "error": f"{type(exc).__name__}: {exc}",
                "bucket": bucket,
                "prefix": prefix,
                "total_objects": 0,
                "total_bytes": 0,
                "bundle_count": 0,
                "bundles": [],
                "artifacts": [],
            }

        items = body.get("items") or []
        grouped: dict[str, dict[str, Any]] = {}
        total_bytes = 0
        for obj in items:
            name = str(obj.get("name") or "")
            if not name or name.endswith("/"):
                continue
            size = int(obj.get("size") or 0)
            total_bytes += size
            parts = name.split("/")
            if len(parts) >= 3:
                bprefix = "/".join(parts[:2])
                fname = "/".join(parts[2:])
            elif len(parts) == 2:
                bprefix = parts[0]
                fname = parts[1]
            else:
                bprefix = "(root)"
                fname = name
            entry = grouped.setdefault(
                bprefix,
                {"bundle_prefix": bprefix, "object_count": 0, "total_bytes": 0, "files": []},
            )
            entry["object_count"] += 1
            entry["total_bytes"] += size
            entry["files"].append(fname)

        bundles = sorted(grouped.values(), key=lambda b: b["bundle_prefix"])
        return 200, {
            "status": "ok",
            "source": "gcs_live",
            "bucket": bucket,
            "prefix": prefix,
            "total_objects": sum(b["object_count"] for b in bundles),
            "total_bytes": total_bytes,
            "bundle_count": len(bundles),
            "bundles": bundles,
        }

    if method == "GET" and clean_path == "/v2/dashboard":
        _ = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        _, readiness = dispatch_request("GET", "/v2/system-readiness")
        _, circuit = dispatch_request("GET", "/v2/provider-circuit-status")
        _, ledger = dispatch_request("GET", "/v2/self-improve-ledger")
        _, artifacts = dispatch_request("GET", "/v2/published-artifacts")

        esc = html_lib.escape
        band = str(readiness.get("readiness_band") or "UNKNOWN")
        arch_ver = str(readiness.get("architecture_version") or "4.7")
        ep_count = int(readiness.get("endpoint_count") or 35)
        active_cols = int(readiness.get("active_columns") or 0)
        retired_cols = int(readiness.get("retired_columns") or 0)
        depleted_count = int(
            circuit.get("active_depleted_count")
            if circuit.get("active_depleted_count") is not None
            else (circuit.get("active_count") or 0)
        )
        evo_ledger = ledger.get("evolution_ledger") if isinstance(ledger.get("evolution_ledger"), dict) else {}
        total_cycles = int(
            ledger.get("total_cycles")
            if ledger.get("total_cycles") is not None
            else (evo_ledger.get("total_cycles") or 0)
        )
        latest_cycle = ledger.get("latest_cycle") or evo_ledger.get("latest_cycle") or {}
        observations_analyzed = int((latest_cycle.get("observations_analyzed") if isinstance(latest_cycle, dict) else None) or 0)
        total_objs = int(artifacts.get("total_objects") or 0)
        bundle_cnt = int(artifacts.get("bundle_count") or 0)
        bundle_rows = "\n".join(
            f"<tr><td>{esc(str(b.get('bundle_prefix') or ''))}</td>"
            f"<td>{esc(str(b.get('object_count') or 0))}</td>"
            f"<td>{esc(str(b.get('total_bytes') or 0))}</td></tr>"
            for b in (artifacts.get("bundles") or [])
        )
        if not bundle_rows:
            bundle_rows = f"<tr><td colspan='3'>Source: {esc(str(artifacts.get('source') or 'offline_no_token'))} (0 objects)</td></tr>"

        html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Enterprise Waterfall v{esc(arch_ver)} Control Center</title>
<style>
body{{background:#0d1117;color:#e6edf3;font-family:system-ui,-apple-system,sans-serif;margin:0;padding:24px;line-height:1.5}}
h1{{margin:0 0 8px;font-size:1.6rem}}
.badge{{display:inline-block;background:#238636;color:#fff;padding:3px 10px;border-radius:12px;font-size:.8rem;font-weight:600}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:20px 0}}
.card{{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:14px}}
.label{{color:#8b949e;font-size:.8rem;text-transform:uppercase;letter-spacing:.04em}}
.val{{font-size:1.5rem;font-weight:700;margin-top:4px}}
table{{width:100%;border-collapse:collapse;background:#161b22;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin-top:12px}}
th,td{{padding:8px 12px;border-bottom:1px solid #30363d;text-align:left;font-size:.9rem}}
th{{color:#8b949e;background:#0d1117}}
a{{color:#58a6ff;text-decoration:none;margin-right:16px}}
a:hover{{text-decoration:underline}}
</style>
</head>
<body>
<h1>Enterprise Waterfall v{esc(arch_ver)} Control Center</h1>
<span class="badge">{esc(band)}</span>
<div class="grid">
  <div class="card"><div class="label">Endpoints</div><div class="val">{ep_count}</div></div>
  <div class="card"><div class="label">Active / Retired Cols</div><div class="val">{active_cols} / {retired_cols}</div></div>
  <div class="card"><div class="label">Depleted Circuits</div><div class="val">{depleted_count}</div></div>
  <div class="card"><div class="label">Self-Improve Cycles</div><div class="val">{total_cycles}</div></div>
  <div class="card"><div class="label">Observations Analyzed</div><div class="val">{observations_analyzed}</div></div>
  <div class="card"><div class="label">GCS Objects / Bundles</div><div class="val">{total_objs} / {bundle_cnt}</div></div>
</div>
<p>
  <a href="/v2/excel-template?format=xlsx_base64">Excel Template (.xlsx base64)</a>
  <a href="/v2/column-wiring-audit">Column Wiring Audit</a>
  <a href="/v2/model-leaderboard">Model Leaderboard</a>
</p>
<p>
  <a href="/v2/jobs/wave-plan?defer_media=true">Wave Plan (Defer Media)</a>
  <a href="/v2/jobs/wave-plan?media_only=true">Wave Plan (Media Only)</a>
</p>
<h2>Published Artifact Bundles ({esc(str(artifacts.get('source') or 'offline_no_token'))})</h2>
<table>
  <thead><tr><th>Bundle Prefix</th><th>Objects</th><th>Bytes</th></tr></thead>
  <tbody>{bundle_rows}</tbody>
</table>
</body>
</html>
"""
        return 200, {
            "status": "ok",
            "architecture_version": arch_ver,
            "content_type": "text/html; charset=utf-8",
            "html": html_doc,
        }

    if method == "POST" and clean_path in ("/v2/approve-human-review", "/v2/human-review/approve"):
        approved_by = str(payload.get("approved_by") or "").strip()
        if not approved_by:
            return 400, {"error": "Missing or blank required field: approved_by"}
        header_principal, auth_source, body_principal = _extract_caller_principal(headers, payload)
        principal = header_principal or body_principal or approved_by
        actor = body_principal or header_principal or approved_by
        require_distinct_human = bool(
            payload.get(
                "require_distinct_human",
                os.getenv("WATERFALL_REQUIRE_DISTINCT_HUMAN", "").strip().lower() in ("1", "true", "yes"),
            )
        )
        low_by = approved_by.lower()
        low_princ = principal.lower()
        if low_by in _DISALLOWED_APPROVAL_PRINCIPALS or low_princ in _DISALLOWED_APPROVAL_PRINCIPALS:
            return 400, {"error": "Anonymous or automated approver principals are not allowed"}
        if (
            _is_automation_principal(approved_by)
            or _is_automation_principal(principal)
            or _is_automation_principal(actor)
            or _is_automation_principal(header_principal)
        ):
            return 403, {"error": "Service accounts or automation principals cannot self-approve human review"}
        if require_distinct_human and (
            not header_principal or auth_source == "caller_service_header"
        ):
            return 403, {
                "error": "Distinct authenticated human caller principal is required when require_distinct_human=True",
                "auth_source": auth_source,
            }
        allowed_approvers_raw = os.getenv("WATERFALL_ALLOWED_APPROVERS", "").strip()
        if allowed_approvers_raw:
            allowed_set = {a.strip().lower() for a in allowed_approvers_raw.split(",") if a.strip()}
            if allowed_set and low_by not in allowed_set:
                return 403, {"error": f"Approver {approved_by!r} is not in WATERFALL_ALLOWED_APPROVERS"}
        submitted_by = str(
            payload.get("submitted_by")
            or payload.get("requested_by")
            or payload.get("author")
            or payload.get("created_by")
            or ""
        ).strip()
        if submitted_by and (submitted_by.lower() == low_by or submitted_by.lower() == low_princ):
            return 403, {"error": "SELF_APPROVAL_FORBIDDEN: approver cannot be the same principal as submitter/author"}

        target_ref = str(payload.get("target_ref") or "").strip()
        notes = str(payload.get("notes") or "").strip()
        checklist_verified = bool(payload.get("checklist_verified", False))
        content_hash = str(payload.get("content_sha256") or payload.get("content_hash") or "").strip().lower()
        if "html_text" in payload or "markdown_text" in payload:
            computed_hash = ASSEMBLE_MOD.compute_content_sha256(
                str(payload.get("html_text") or ""),
                str(payload.get("markdown_text") or ""),
            )
            if content_hash and content_hash != computed_hash:
                return 400, {"error": "Supplied content_sha256 does not match html_text/markdown_text"}
            content_hash = computed_hash
        if content_hash and not re.fullmatch(r"[0-9a-f]{64}", content_hash):
            return 400, {"error": "content_sha256 must be a 64-character lowercase hex SHA-256 digest"}
        strict_env = os.getenv("WATERFALL_STRICT_HUMAN_REVIEW", "").strip().lower() in ("1", "true", "yes")
        if not content_hash and (
            os.getenv("K_SERVICE") or strict_env or bool(payload.get("require_content_sha256"))
        ):
            return 400, {"error": "Missing content_sha256 (or html_text/markdown_text) to bind approval"}

        approval_id = f"hr-{uuid.uuid4().hex[:12]}"
        approved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        principal_meta = {
            "principal": principal,
            "caller_principal": principal,
            "header_principal": header_principal or None,
            "actor": actor,
            "approved_by": approved_by,
            "auth_source": auth_source,
            "require_distinct_human": require_distinct_human,
            "auth_mode": "cloud_run_iam" if os.getenv("K_SERVICE") else "local",
        }
        human_review = {
            "approval_id": approval_id,
            "approved_by": approved_by,
            "approved_at": approved_at,
            "principal": principal,
            "actor": actor,
            "target_ref": target_ref,
            "content_sha256": content_hash or None,
            "notes": notes,
        }
        record = {
            "approval_id": approval_id,
            "target_ref": target_ref,
            "content_sha256": content_hash or None,
            "content_hash": content_hash or None,
            "checklist_verified": checklist_verified,
            "submitted_by": submitted_by or None,
            "principal": principal,
            "caller_principal": principal,
            "actor": actor,
            "principal_metadata": principal_meta,
            "human_review": human_review,
        }
        gcs_bucket = _gcs_bucket(payload)
        ledger_obj = "v3-state/human_review_approvals.json"
        max_attempts = 4

        with _APPROVALS_LOCK:
            store = globals().setdefault("_HUMAN_REVIEW_APPROVALS", [])
            last_up_res: dict[str, Any] = {}
            hydration_source = "gcs_hydrated"
            updated_ledger: list[dict[str, Any]] = []
            for attempt in range(max_attempts):
                _GCS_READ_LOCAL.last_meta = None
                try:
                    parsed = _read_json_from_gcs(gcs_bucket, ledger_obj, timeout=8.0)
                except GCSStateError as exc:
                    allow_offline = (
                        bool(getattr(exc, "is_offline_metadata", False))
                        and not os.getenv("K_SERVICE")
                        and not os.getenv("GCP_ACCESS_TOKEN")
                        and not os.getenv("WATERFALL_REQUIRE_DURABLE_LEDGER")
                        and not os.getenv("WATERFALL_REQUIRE_LEDGER_APPROVAL")
                        and not payload.get("gcs_bucket")
                        and not _has_optional_optimizer_gcs_token()
                    )
                    if not allow_offline:
                        return 503, {
                            "status": "error",
                            "error": "GCS_LEDGER_HYDRATION_FAILED",
                            "message": str(exc),
                            "bucket": gcs_bucket,
                            "object": ledger_obj,
                        }
                    hydration_source = "memory_only"
                    updated_ledger = list(store) + [record]
                    raw_store = json.dumps(updated_ledger, ensure_ascii=False, indent=2).encode("utf-8")
                    gcs_sync: dict[str, Any] = {
                        "uploaded": False,
                        "source": "offline_no_token",
                        "object": ledger_obj,
                        "hydration_source": hydration_source,
                    }
                    if hasattr(ASSEMBLE_MOD, "upload_bytes_to_gcs"):
                        try:
                            up_res = _call_upload_bytes_to_gcs(
                                [("human_review_approvals.json", raw_store, "application/json; charset=utf-8")],
                                bucket_name=gcs_bucket,
                                prefix="v3-state",
                            )
                            if isinstance(up_res, dict):
                                gcs_sync = {
                                    **up_res,
                                    "uploaded": up_res.get("status") == "uploaded",
                                    "object": ledger_obj,
                                    "hydration_source": hydration_source,
                                }
                        except Exception as up_exc:
                            gcs_sync = {
                                "uploaded": False,
                                "source": "offline_no_token",
                                "error": f"{type(up_exc).__name__}: {up_exc}",
                                "object": ledger_obj,
                                "hydration_source": hydration_source,
                            }
                    store[:] = updated_ledger
                    return 200, {
                        "status": "ok",
                        "approval_id": approval_id,
                        "target_ref": target_ref,
                        "content_sha256": content_hash or None,
                        "principal": principal,
                        "caller_principal": principal,
                        "actor": actor,
                        "principal_metadata": principal_meta,
                        "gcs_sync": gcs_sync,
                        "human_review": human_review,
                    }

                meta = getattr(_GCS_READ_LOCAL, "last_meta", None) or {}
                if parsed is None:
                    ledger_list = []
                    expected_gen: int | str | None = meta.get("generation") if meta.get("generation") is not None else 0
                    hydration_source = "gcs_404_new_ledger"
                elif isinstance(parsed, list):
                    ledger_list = [rec for rec in parsed if isinstance(rec, dict)]
                    expected_gen = meta.get("generation")
                    hydration_source = "gcs_hydrated"
                else:
                    return 503, {
                        "status": "error",
                        "error": "GCS_LEDGER_CORRUPT",
                        "message": "Human review approval ledger in GCS is not a JSON array.",
                        "bucket": gcs_bucket,
                        "object": ledger_obj,
                    }

                updated_ledger = ledger_list + [record]
                raw_store = json.dumps(updated_ledger, ensure_ascii=False, indent=2).encode("utf-8")
                try:
                    up_res = _call_upload_bytes_to_gcs(
                        [("human_review_approvals.json", raw_store, "application/json; charset=utf-8")],
                        bucket_name=gcs_bucket,
                        prefix="v3-state",
                        if_generation_match=expected_gen,
                    )
                except Exception as exc:
                    return 503, {
                        "status": "error",
                        "error": "GCS_LEDGER_WRITE_FAILED",
                        "message": f"{type(exc).__name__}: {exc}",
                        "bucket": gcs_bucket,
                        "object": ledger_obj,
                        "hydration_source": hydration_source,
                    }

                last_up_res = up_res if isinstance(up_res, dict) else {}
                is_412 = bool(last_up_res.get("precondition_failed")) or any(
                    isinstance(o, dict) and o.get("http_status") == 412
                    for o in (last_up_res.get("objects") or [])
                )
                if is_412:
                    if attempt < max_attempts - 1:
                        continue
                    return 409, {
                        "status": "error",
                        "error": "GCS_LEDGER_WRITE_CONFLICT",
                        "message": "Concurrent approval ledger update failed after bounded retries (HTTP 412).",
                        "bucket": gcs_bucket,
                        "object": ledger_obj,
                        "attempts": attempt + 1,
                        "gcs_sync": {**last_up_res, "hydration_source": hydration_source},
                    }

                if last_up_res.get("status") != "uploaded":
                    return 503, {
                        "status": "error",
                        "error": "GCS_LEDGER_WRITE_FAILED",
                        "message": f"Approval ledger was not durably persisted to GCS (status={last_up_res.get('status')!r}).",
                        "bucket": gcs_bucket,
                        "object": ledger_obj,
                        "gcs_sync": {**last_up_res, "hydration_source": hydration_source, "uploaded": False},
                    }

                store[:] = list(updated_ledger)
                gcs_sync = {
                    **last_up_res,
                    "uploaded": True,
                    "object": ledger_obj,
                    "hydration_source": hydration_source,
                    "attempts": attempt + 1,
                }
                return 200, {
                    "status": "ok",
                    "approval_id": approval_id,
                    "target_ref": target_ref,
                    "content_sha256": content_hash or None,
                    "principal": principal,
                    "caller_principal": principal,
                    "actor": actor,
                    "principal_metadata": principal_meta,
                    "gcs_sync": gcs_sync,
                    "human_review": human_review,
                }

        return 503, {"status": "error", "error": "GCS_LEDGER_WRITE_FAILED"}

    return 404, {"error": f"Route not found: {method} {clean_path}"}


class WaterfallV2Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, data: dict[str, Any]) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        try:
            code, resp = dispatch_request("GET", self.path, headers=dict(self.headers))
            sp = urllib.parse.urlsplit(self.path)
            clean_sp_path = sp.path.rstrip("/") or "/"
            qs = urllib.parse.parse_qs(sp.query)
            if (
                code == 200
                and clean_sp_path == "/v2/handoff/bundle.zip"
                and isinstance(resp.get("body_bytes"), (bytes, bytearray))
            ):
                raw_bytes = bytes(resp["body_bytes"])
                resp_hdrs = resp.get("headers") if isinstance(resp.get("headers"), dict) else {}
                content_type = str(resp_hdrs.get("Content-Type") or resp.get("content_type") or "application/zip")
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                for hk, hv in resp_hdrs.items():
                    if hv is not None and str(hk).lower() not in ("content-type", "content-length"):
                        self.send_header(str(hk), str(hv))
                self.send_header("Content-Length", str(len(raw_bytes)))
                self.end_headers()
                self.wfile.write(raw_bytes)
                return
            if (
                code == 200
                and sp.path == "/v2/dashboard"
                and qs.get("format", [""])[0].lower() != "json"
                and isinstance(resp.get("html"), str)
            ):
                raw = resp["html"].encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self._send(code, resp)
        except Exception as exc:
            self._send(500, {"error": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        try:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except (TypeError, ValueError):
                self._send(400, {"error": f"Invalid Content-Length header: {raw_len!r}"})
                return
            if length < 0:
                self._send(400, {"error": "Negative Content-Length header is not allowed"})
                return
            max_body_bytes = _effective_max_request_body_bytes()
            if length > max_body_bytes:
                self._send(
                    413,
                    {
                        "error": "Payload Too Large",
                        "max_bytes": max_body_bytes,
                        "content_length": length,
                    },
                )
                return
            raw_bytes = self.rfile.read(length) if length > 0 else b"{}"
            if len(raw_bytes) > max_body_bytes:
                self._send(
                    413,
                    {
                        "error": "Payload Too Large",
                        "max_bytes": max_body_bytes,
                        "content_length": len(raw_bytes),
                    },
                )
                return
            try:
                raw = raw_bytes.decode("utf-8")
                body = json.loads(raw, parse_constant=_reject_nonfinite_json_constant) if raw.strip() else {}
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
                self._send(400, {"error": f"Invalid JSON request body: {exc}"})
                return
            if not isinstance(body, dict):
                self._send(400, {"error": "Request body must be a JSON object."})
                return
            code, resp = dispatch_request("POST", self.path, body, headers=dict(self.headers))
            self._send(code, resp)
        except Exception as exc:
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    def do_DELETE(self) -> None:  # noqa: N802
        try:
            body: dict[str, Any] | None = None
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except (TypeError, ValueError):
                self._send(400, {"error": f"Invalid Content-Length header: {raw_len!r}"})
                return
            if length < 0:
                self._send(400, {"error": "Negative Content-Length header is not allowed"})
                return
            if length > 0:
                max_body_bytes = _effective_max_request_body_bytes()
                if length > max_body_bytes:
                    self._send(
                        413,
                        {
                            "error": "Payload Too Large",
                            "max_bytes": max_body_bytes,
                            "content_length": length,
                        },
                    )
                    return
                raw_bytes = self.rfile.read(length)
                try:
                    raw = raw_bytes.decode("utf-8")
                    parsed = json.loads(raw, parse_constant=_reject_nonfinite_json_constant) if raw.strip() else {}
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
                    self._send(400, {"error": f"Invalid JSON request body: {exc}"})
                    return
                if not isinstance(parsed, dict):
                    self._send(400, {"error": "Request body must be a JSON object."})
                    return
                body = parsed
            code, resp = dispatch_request("DELETE", self.path, body, headers=dict(self.headers))
            self._send(code, resp)
        except Exception as exc:
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})


def main() -> int:
    parser = argparse.ArgumentParser(description="Enterprise Waterfall v2 Cloud Run Server")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8080")))
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), WaterfallV2Handler)
    print(f"seo-waterfall-v2-runner listening on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
