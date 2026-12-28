#!/usr/bin/env python3
"""Self-contained patch + strict Draft 2020-12 validator for Enterprise Waterfall v4.8 spec.

Fixes all 9 v4.8 audit items plus the fragment-free Draft 2020-12 spec_json_schema.$id:
  1. spec_json_schema.$defs.LangfuseWiring.properties.trace_name -> ["string", "null"] (keeps pattern)
  2. validation_rules_registry & L4-907: drop malformed VAL_LIST_MIN_10, add list_len_range to
     ValidationRuleSpec enum & DB check constraint, ensure canonical VAL_LIST_RANGE_10_15,
     mark zero-referenced rules inactive (28 total / 22 active / 6 inactive)
  3. GET /v2/jobs/wave-plan response total_columns.minimum: 52 -> 1
  4. POST /v2/pre-publish-gate request_schema: add optional approval_id, target_ref, human_review
  5. external_runtime_routing_config.render_engines: provider "qwen_audio" -> "alibaba"
  6. database_postgresql_schema.tables[excel_upload_rows].columns[site_base_url]: "type" -> "sql_type"
  7. excel_workbook_63col_schema Col BJ (MASTERPIECE_TIER): 92/82/70 thresholds
  8. validation_rules_registry DB v3_tier_mapping note: 22 active + 6 inactive v4.8 rules
  9. Residual version tags: spec_json_schema.title (v4.8), /v2/system-readiness summary (v4.8),
     dynamic_site_dna_adaptation.skeleton_version (enterprise_v4_dynamic_skeleton_4.8)
 10. spec_json_schema.$id fragment-free (.spec-json-schema.json) for strict Draft 2020-12 check_schema

Usage:
  python scripts/patch_and_validate_waterfall_v4_8_spec.py
  python scripts/patch_and_validate_waterfall_v4_8_spec.py --check-only
  python scripts/patch_and_validate_waterfall_v4_8_spec.py --path path/to/spec.json
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SEO_ROOT = Path(__file__).resolve().parents[1]
EDIR = SEO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "data" / "imports" / "enterprise_v2"

DEFAULT_TARGETS = [
    EDIR / "full_v3_clean_60col_production_spec.json",
    EDIR / "full_235_columns_recheck_bundle_v2_7.json",
    SEO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json",
]

SPEC_ID = "https://waterfall-content-os.internal/schemas/enterprise-waterfall-v4.8-full-production-spec.schema.json"
SCHEMA_ID = "https://waterfall-content-os.internal/schemas/enterprise-waterfall-v4.8-full-production-spec.spec-json-schema.json"
SPEC_VERSION = "enterprise_waterfall_v4.8_clean_60col_production_spec"
ARCH_VERSION = "4.8"
SCHEMA_TITLE = "Enterprise Waterfall v4.8 Clean 60-Column Production Specification Schema"
SKELETON_VERSION = "enterprise_v4_dynamic_skeleton_4.8"
DB_SCHEMA_VERSION = "postgresql-16-enterprise-v4.8"
READINESS_SUMMARY = (
    "Return unified v4.8 production scorecard across columns, schemas, providers, "
    "circuit-breaker, and self-improvement ledger."
)
BJ_TIER_DESC = (
    "Tier classification: MASTERPIECE (>=92), PUBLICATION_READY (>=82), "
    "NEEDS_POLISH (>=70), BELOW_BAR (<70)"
)
V48_TIER_MAPPING = (
    "Stores all 22 active v4.8 validation & hard-fail rules (plus 6 inactive zero-referenced rules) "
    "including `VAL_LIST_RANGE_10_15` (`list_len_range`), `val_intent_enum` (`json_enum`), "
    "`HF_JSON_SCHEMA_STRICT`, `HF_NO_RETIRED_SCHEMA`, `VAL_CWV_P75`, and `HF_TRACKING_VARIANCE`."
)

RULE_TYPES = [
    "word_count_min",
    "word_count_range",
    "max_length",
    "regex_match",
    "json_valid",
    "json_enum",
    "list_min_len",
    "list_len_range",
    "forbidden_terms_absent",
    "llm_judge_factual",
    "custom",
    "required_contains",
]

RULE_TYPE_CHECK_SQL = (
    "rule_type IN ('word_count_min', 'word_count_range', 'max_length', 'regex_match', "
    "'json_valid', 'json_enum', 'list_min_len', 'list_len_range', 'forbidden_terms_absent', "
    "'llm_judge_factual', 'custom', 'required_contains')"
)

CANONICAL_RANGE_RULE: dict[str, Any] = {
    "rule_id": "VAL_LIST_RANGE_10_15",
    "rule_name": "List has 10 to 15 items",
    "rule_type": "list_len_range",
    "rule_config_json": {"min_len": 10, "max_len": 15},
    "severity": "error",
}

HUMAN_REVIEW_SCHEMA: dict[str, Any] = {
    "type": ["object", "null"],
    "properties": {
        "approval_id": {"type": ["string", "null"]},
        "approved_by": {"type": "string"},
        "approved_at": {"type": "string"},
        "target_ref": {"type": ["string", "null"]},
        "notes": {"type": "string"},
        "checklist_verified": {"type": "boolean"},
    },
}

_VERSION_NUM_RE = re.compile(r"(?<![\d.])\d\.\d(?![\d])")

_CONCRETE_MODEL_RE = re.compile(
    r"\b(?:claude-[a-z0-9.\-]+|elevenlabs[a-z0-9.\-_]*|gpt-[0-9][a-z0-9.\-]*|glm-[0-9][a-z0-9.\-]*|"
    r"dola-seed-[a-z0-9.\-]+|wan[0-9]\.[0-9]-[a-z0-9.\-]+|happyhorse-[0-9][a-z0-9.\-]*|"
    r"qwen-(?:image|audio)-[a-z0-9.\-]+|qwen3-tts-[a-z0-9.\-]+|z-image-[a-z0-9.\-]+)\b",
    re.IGNORECASE,
)
_FORBIDDEN_LEGACY_VENDOR_RE = re.compile(
    r"\b(?:claude-[a-z0-9.\-]+|elevenlabs[a-z0-9.\-_]*|gpt-[0-9][a-z0-9.\-]*)\b",
    re.IGNORECASE,
)


def _replace_str_values(obj: Any, old: str, new: str) -> int:
    """Recursively replace exact substring `old` -> `new` in string values (never keys)."""
    count = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and old in v:
                obj[k] = v.replace(old, new)
                count += 1
            elif isinstance(v, (dict, list)):
                count += _replace_str_values(v, old, new)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, str) and old in v:
                obj[i] = v.replace(old, new)
                count += 1
            elif isinstance(v, (dict, list)):
                count += _replace_str_values(v, old, new)
    return count


def _find_endpoint(spec: dict[str, Any], method: str, route: str) -> dict[str, Any] | None:
    eps = (spec.get("cloudrun_http_api_schemas") or {}).get("endpoints") or []
    for ep in eps:
        if isinstance(ep, dict) and ep.get("method") == method and ep.get("route") == route:
            return ep
    return None


def _find_table(spec: dict[str, Any], table_name: str) -> dict[str, Any] | None:
    tables = (spec.get("database_postgresql_schema") or {}).get("tables") or []
    for tbl in tables:
        if isinstance(tbl, dict) and tbl.get("table_name") == table_name:
            return tbl
    return None


def patch_spec(spec: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Apply all 9 v4.8 audit fixes + Draft 2020-12 $id fix idempotently. Returns (patched, changes)."""
    data = copy.deepcopy(spec)
    changes: list[str] = []

    # Top-level version & $id
    top_id = str(data.get("$id") or "")
    new_top_id = _VERSION_NUM_RE.sub(ARCH_VERSION, top_id.split("#", 1)[0]) or SPEC_ID
    if new_top_id != top_id:
        data["$id"] = new_top_id
        changes.append(f"$id: {top_id!r} -> {new_top_id!r}")
    if data.get("spec_version") != SPEC_VERSION:
        changes.append(f"spec_version: {data.get('spec_version')!r} -> {SPEC_VERSION!r}")
        data["spec_version"] = SPEC_VERSION
    if data.get("architecture_version") != ARCH_VERSION:
        changes.append(f"architecture_version: {data.get('architecture_version')!r} -> {ARCH_VERSION!r}")
        data["architecture_version"] = ARCH_VERSION

    # Item 1 & Item 9 & Draft 2020-12 $id: spec_json_schema
    sjs = data["spec_json_schema"]
    old_sid = str(sjs.get("$id") or "")
    clean_sid = old_sid.split("#", 1)[0]
    if clean_sid.endswith("full-production-spec.schema.json") or clean_sid.endswith("full-production-spec.spec-json-schema.json"):
        new_sid = SCHEMA_ID
    else:
        new_sid = _VERSION_NUM_RE.sub(ARCH_VERSION, clean_sid)
    if new_sid != old_sid:
        sjs["$id"] = new_sid
        changes.append(f"spec_json_schema.$id: {old_sid!r} -> {new_sid!r}")

    if sjs.get("title") != SCHEMA_TITLE:
        changes.append(f"spec_json_schema.title: {sjs.get('title')!r} -> {SCHEMA_TITLE!r}")
        sjs["title"] = SCHEMA_TITLE

    # Item 1: LangfuseWiring.properties.trace_name nullable
    lfw = sjs["$defs"]["LangfuseWiring"]
    desired_trace_name = {"type": ["string", "null"], "pattern": "^waterfall_v2\\.L[1-7]\\."}
    if lfw["properties"].get("trace_name") != desired_trace_name:
        lfw["properties"]["trace_name"] = desired_trace_name
        changes.append("LangfuseWiring.properties.trace_name -> nullable string pattern")
    if "trace_name" not in lfw.get("required", []):
        lfw.setdefault("required", []).append("trace_name")
        changes.append("LangfuseWiring.required: added 'trace_name'")

    # Item 2a: ValidationRuleSpec.properties.rule_type.enum
    vrs_enum = sjs["$defs"]["ValidationRuleSpec"]["properties"]["rule_type"]
    if vrs_enum.get("enum") != RULE_TYPES:
        vrs_enum["enum"] = list(RULE_TYPES)
        changes.append("ValidationRuleSpec.rule_type.enum -> 12 canonical rule types (added list_len_range)")

    # Item 9: skeleton_version normalization
    skel_hits = _replace_str_values(data, "enterprise_v2_dynamic_skeleton_1.0", SKELETON_VERSION)
    if skel_hits:
        changes.append(f"skeleton_version scrub: replaced {skel_hits} occurrence(s) -> {SKELETON_VERSION}")
    dsa = (
        (data.get("langflow_v2_10node_graph_schema") or {})
        .get("adapter_contract", {})
        .get("dynamic_site_dna_adaptation")
    )
    if isinstance(dsa, dict) and dsa.get("skeleton_version") != SKELETON_VERSION:
        changes.append(f"dynamic_site_dna_adaptation.skeleton_version -> {SKELETON_VERSION}")
        dsa["skeleton_version"] = SKELETON_VERSION

    # Item 5: external_runtime_routing_config.render_engines provider "qwen_audio" -> "alibaba"
    routing = data.setdefault("external_runtime_routing_config", {})
    providers = routing.setdefault("providers", {})
    if isinstance(providers, dict):
        if "alibaba" not in providers:
            providers["alibaba"] = {
                "display_name": "Alibaba Model Studio (Wan and Qwen image, video and audio)",
                "models": [
                    "wan2.7-image-pro",
                    "qwen-image-3.0-pro",
                    "wan2.7-image",
                    "z-image-turbo",
                    "wan3.0-video",
                    "qwen-audio-3.0-tts-plus",
                    "qwen3-tts-flash",
                ],
            }
            changes.append("routing.providers: added 'alibaba'")
        if "happyhorse" not in providers:
            providers["happyhorse"] = {
                "display_name": "HappyHorse video generation",
                "models": ["happyhorse-1.1-i2v", "happyhorse-1.1-r2v", "happyhorse-1.1-t2v"],
            }
            changes.append("routing.providers: added 'happyhorse'")
    for eng_id, eng in (routing.get("render_engines") or {}).items():
        if isinstance(eng, dict) and eng.get("provider") == "qwen_audio":
            eng["provider"] = "alibaba"
            changes.append(f"render_engines[{eng_id}].provider: 'qwen_audio' -> 'alibaba'")

    # Item 3: GET /v2/jobs/wave-plan response total_columns.minimum -> 1
    ep_wave = _find_endpoint(data, "GET", "/v2/jobs/wave-plan")
    if ep_wave is not None:
        tc = ep_wave.get("response_schema", {}).get("properties", {}).get("total_columns")
        if isinstance(tc, dict) and tc.get("minimum") != 1:
            changes.append(f"GET /v2/jobs/wave-plan total_columns.minimum: {tc.get('minimum')} -> 1")
            tc["minimum"] = 1

    # Item 4: POST /v2/pre-publish-gate request_schema optional human_review / approval_id / target_ref
    ep_gate = _find_endpoint(data, "POST", "/v2/pre-publish-gate")
    if ep_gate is not None:
        req = ep_gate.setdefault("request_schema", {})
        if req.get("required") != ["html_text", "markdown_text"]:
            req["required"] = ["html_text", "markdown_text"]
            changes.append("POST /v2/pre-publish-gate request_schema.required -> ['html_text', 'markdown_text']")
        props = req.setdefault("properties", {})
        if props.get("approval_id") != {"type": ["string", "null"]}:
            props["approval_id"] = {"type": ["string", "null"]}
            changes.append("POST /v2/pre-publish-gate: added/updated approval_id")
        if props.get("target_ref") != {"type": ["string", "null"]}:
            props["target_ref"] = {"type": ["string", "null"]}
            changes.append("POST /v2/pre-publish-gate: added/updated target_ref")
        if props.get("human_review") != HUMAN_REVIEW_SCHEMA:
            props["human_review"] = copy.deepcopy(HUMAN_REVIEW_SCHEMA)
            changes.append("POST /v2/pre-publish-gate: added/updated human_review")

    # Item 9: GET /v2/system-readiness summary
    ep_ready = _find_endpoint(data, "GET", "/v2/system-readiness")
    if ep_ready is not None and ep_ready.get("summary") != READINESS_SUMMARY:
        changes.append("GET /v2/system-readiness summary -> v4.8")
        ep_ready["summary"] = READINESS_SUMMARY

    # Item 7: excel_workbook_63col_schema Col BJ description
    excel_cols = (data.get("excel_workbook_63col_schema") or {}).get("columns") or []
    for col in excel_cols:
        if isinstance(col, dict) and (col.get("column_letter") == "BJ" or col.get("header") == "MASTERPIECE_TIER"):
            if col.get("description") != BJ_TIER_DESC:
                changes.append("excel_workbook_63col_schema Col BJ description -> 92/82/70 thresholds")
                col["description"] = BJ_TIER_DESC

    # Item 6 & Item 2b & Item 8: database_postgresql_schema
    db = data.get("database_postgresql_schema") or {}
    if db.get("schema_version") != DB_SCHEMA_VERSION:
        changes.append(f"database_postgresql_schema.schema_version -> {DB_SCHEMA_VERSION}")
        db["schema_version"] = DB_SCHEMA_VERSION

    for tbl in db.get("tables") or []:
        for c in tbl.get("columns") or []:
            if isinstance(c, dict) and "type" in c:
                if "sql_type" not in c:
                    c["sql_type"] = c.pop("type")
                else:
                    c.pop("type")
                changes.append(f"DB {tbl.get('table_name')}.{c.get('name')}: migrated 'type' -> 'sql_type'")

    eur = _find_table(data, "excel_upload_rows")
    if eur is not None:
        eur_cols = eur.setdefault("columns", [])
        if not any(isinstance(c, dict) and c.get("name") == "site_base_url" for c in eur_cols):
            eur_cols.append({"name": "site_base_url", "sql_type": "TEXT", "nullable": True})
            changes.append("DB excel_upload_rows: added site_base_url (sql_type=TEXT)")

    vrr = _find_table(data, "validation_rules_registry")
    if vrr is not None:
        for c in vrr.get("columns") or []:
            if isinstance(c, dict) and c.get("name") == "rule_type":
                if c.get("check") != RULE_TYPE_CHECK_SQL:
                    c["check"] = RULE_TYPE_CHECK_SQL
                    changes.append("DB validation_rules_registry.rule_type check -> includes list_len_range")
        ccs = vrr.setdefault("check_constraints", [])
        new_cc0 = "chk_validation_rules_rule_type (includes `json_enum` and `list_len_range`)"
        if not ccs or ccs[0] != new_cc0:
            if ccs:
                ccs[0] = new_cc0
            else:
                ccs.append(new_cc0)
            changes.append("DB validation_rules_registry.check_constraints[0] -> includes list_len_range")
        if vrr.get("v3_tier_mapping") != V48_TIER_MAPPING:
            vrr["v3_tier_mapping"] = V48_TIER_MAPPING
            changes.append("DB validation_rules_registry.v3_tier_mapping -> 22 active + 6 inactive v4.8")

    # Item 1 (deterministic columns) & Item 2 (L4-907)
    for col in data.get("columns") or []:
        if col.get("abstract_tier_binding", {}).get("capability_tier") == "deterministic_tool_tier":
            lw = col.get("langfuse_wiring")
            if isinstance(lw, dict):
                if "langfuse_prompt_name" in lw:
                    lw.pop("langfuse_prompt_name")
                    changes.append(f"{col.get('field_id')}: removed langfuse_prompt_name")
                if "approval_flow_trace_name" in lw:
                    lw.pop("approval_flow_trace_name")
                    changes.append(f"{col.get('field_id')}: removed approval_flow_trace_name")
        if col.get("field_id") == "L4-907":
            oc = col.setdefault("output_contract", {})
            old_rids = list(oc.get("validation_rule_ids") or [])
            new_rids = [r for r in old_rids if r not in ("VAL_LIST_MIN_5", "VAL_LIST_MIN_10")]
            if "VAL_LIST_RANGE_10_15" not in new_rids:
                new_rids.append("VAL_LIST_RANGE_10_15")
            if new_rids != old_rids:
                oc["validation_rule_ids"] = new_rids
                changes.append(f"L4-907.output_contract.validation_rule_ids: {old_rids} -> {new_rids}")
            oc_txt = str(oc.get("resolved_output_contract_text") or "")
            if "at least 5" in oc_txt:
                oc["resolved_output_contract_text"] = oc_txt.replace("at least 5", "at least 10")
                changes.append("L4-907.output_contract.resolved_output_contract_text: 'at least 5' -> 'at least 10'")
            if "resolved_output_contract_text" in col and "at least 5" in str(col["resolved_output_contract_text"]):
                col["resolved_output_contract_text"] = str(col["resolved_output_contract_text"]).replace(
                    "at least 5", "at least 10"
                )
                changes.append("L4-907.resolved_output_contract_text: 'at least 5' -> 'at least 10'")
            col_rules = list(col.get("validation_rules") or [])
            filtered = [r for r in col_rules if r.get("rule_id") not in ("VAL_LIST_MIN_5", "VAL_LIST_MIN_10")]
            if not any(r.get("rule_id") == "VAL_LIST_RANGE_10_15" for r in filtered):
                filtered.append(copy.deepcopy(CANONICAL_RANGE_RULE))
            if filtered != col_rules:
                col["validation_rules"] = filtered
                changes.append("L4-907.validation_rules: normalized to include VAL_LIST_RANGE_10_15 only")

    # Item 2: validation_rules_registry cleanup & zero-referenced inactive recomputation
    old_reg = list(data.get("validation_rules_registry") or [])
    new_reg = [r for r in old_reg if r.get("rule_id") != "VAL_LIST_MIN_10"]
    if len(new_reg) != len(old_reg):
        changes.append("validation_rules_registry: dropped VAL_LIST_MIN_10")
    found_range = False
    for r in new_reg:
        if r.get("rule_id") == "VAL_LIST_RANGE_10_15":
            found_range = True
            for k, v in CANONICAL_RANGE_RULE.items():
                if r.get(k) != v:
                    r[k] = copy.deepcopy(v)
                    changes.append(f"VAL_LIST_RANGE_10_15.{k} normalized")
    if not found_range:
        new_reg.append(copy.deepcopy(CANONICAL_RANGE_RULE))
        changes.append("validation_rules_registry: added canonical VAL_LIST_RANGE_10_15")
    data["validation_rules_registry"] = new_reg

    rest_text = json.dumps({k: v for k, v in data.items() if k not in ("retired_columns", "validation_rules_registry")})
    for r in new_reg:
        rid = r.get("rule_id")
        if rid and rest_text.count(f'"{rid}"') == 0:
            if r.get("is_active") is not False:
                r["is_active"] = False
                changes.append(f"validation_rules_registry[{rid}]: marked is_active=False (zero refs)")
            r.setdefault("inactive_reason", "No active column references this rule.")
        elif r.get("is_active") is True:
            r.pop("is_active", None)
            r.pop("inactive_reason", None)
            changes.append(f"validation_rules_registry[{rid}]: removed redundant is_active=True")

    return data, changes


def validate_spec(spec: dict[str, Any]) -> list[str]:
    """Run strict Draft 2020-12 meta-schema + document validation + all 9 audit assertions."""
    errors: list[str] = []

    # 1. Draft 2020-12 meta-schema self-check
    schema = spec.get("spec_json_schema")
    if not isinstance(schema, dict):
        return ["spec_json_schema is missing or not an object"]
    if "#" in str(schema.get("$id") or ""):
        errors.append(f"spec_json_schema.$id contains fragment: {schema.get('$id')!r}")
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:  # pragma: no cover - error reporting
        errors.append(f"Draft202012Validator.check_schema failed: {exc}")

    # 2. Validate full spec document against its own spec_json_schema
    validator = Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(spec), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"schema error at {loc}: {err.message}")

    # 3. Validate every active column & every registry rule explicitly against $defs
    def _check_def(def_name: str, obj: Any, label: str) -> None:
        sub = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{def_name}"}
        sub_v = Draft202012Validator(sub)
        for err in sub_v.iter_errors(obj):
            loc = ".".join(str(p) for p in err.path) or "<root>"
            errors.append(f"{label} ({def_name}) at {loc}: {err.message}")

    for col in spec.get("columns") or []:
        _check_def("ActiveColumnSpec", col, f"column[{col.get('field_id')}]")
    for rc in spec.get("retired_columns") or []:
        _check_def("RetiredColumnSpec", rc, f"retired[{rc.get('field_id')}]")
    for rule in spec.get("validation_rules_registry") or []:
        _check_def("ValidationRuleSpec", rule, f"rule[{rule.get('rule_id')}]")
    for tpl in spec.get("content_type_templates") or []:
        _check_def("ArchetypeTemplateSpec", tpl, f"template[{tpl.get('template_id') if isinstance(tpl, dict) else '?'}]")

    # 3b. Strict Draft 2020-12 meta-schema check for every HTTP endpoint schema
    for ep in (spec.get("cloudrun_http_api_schemas") or {}).get("endpoints") or []:
        if not isinstance(ep, dict):
            continue
        for schema_key in ("request_schema", "response_schema"):
            ep_schema = ep.get(schema_key)
            if isinstance(ep_schema, dict) and ep_schema:
                try:
                    Draft202012Validator.check_schema(ep_schema)
                except Exception as exc:
                    errors.append(
                        f"endpoint {ep.get('method')} {ep.get('route')} {schema_key} invalid Draft 2020-12: {exc}"
                    )

    # 4. Audit item assertions
    full_text = json.dumps(spec)
    if "qwen_audio" in full_text:
        errors.append("Found unregistered provider 'qwen_audio' in spec")
    if "VAL_LIST_MIN_10" in full_text:
        errors.append("Found dropped rule 'VAL_LIST_MIN_10' in spec")
    if "v3.2" in str(schema.get("title") or ""):
        errors.append(f"Residual v3.2 in spec_json_schema.title: {schema.get('title')!r}")
    if "enterprise_v2_dynamic_skeleton_1.0" in full_text:
        errors.append("Residual 'enterprise_v2_dynamic_skeleton_1.0' found in spec")

    det_cols = [
        c for c in (spec.get("columns") or [])
        if c.get("abstract_tier_binding", {}).get("capability_tier") == "deterministic_tool_tier"
    ]
    if len(det_cols) != 14:
        errors.append(f"Expected 14 deterministic columns, found {len(det_cols)}")
    for c in det_cols:
        lw = c.get("langfuse_wiring") or {}
        if lw.get("trace_name") is not None:
            errors.append(f"Deterministic column {c.get('field_id')} trace_name is not null")
        if "langfuse_prompt_name" in lw or "approval_flow_trace_name" in lw:
            errors.append(f"Deterministic column {c.get('field_id')} still carries prompt/approval keys")

    reg = spec.get("validation_rules_registry") or []
    active_rules = [r for r in reg if r.get("is_active") is not False]
    inactive_rules = [r for r in reg if r.get("is_active") is False]
    if (len(reg), len(active_rules), len(inactive_rules)) != (28, 22, 6):
        errors.append(
            f"validation_rules_registry counts mismatch: total={len(reg)}, active={len(active_rules)}, "
            f"inactive={len(inactive_rules)} (expected 28/22/6)"
        )

    vrs_enum = schema["$defs"]["ValidationRuleSpec"]["properties"]["rule_type"]["enum"]
    if "list_len_range" not in vrs_enum or "json_enum" not in vrs_enum:
        errors.append("ValidationRuleSpec.rule_type.enum missing list_len_range or json_enum")

    routing = spec.get("external_runtime_routing_config") or {}
    providers = set((routing.get("providers") or {}).keys())
    for eng_id, eng in (routing.get("render_engines") or {}).items():
        prov = eng.get("provider") if isinstance(eng, dict) else None
        if prov is not None and prov not in providers:
            errors.append(f"render_engines[{eng_id}].provider {prov!r} not registered in providers")

    ep_wave = _find_endpoint(spec, "GET", "/v2/jobs/wave-plan")
    tc_min = (ep_wave or {}).get("response_schema", {}).get("properties", {}).get("total_columns", {}).get("minimum")
    if tc_min != 1:
        errors.append(f"GET /v2/jobs/wave-plan total_columns.minimum={tc_min} (expected 1)")

    ep_gate = _find_endpoint(spec, "POST", "/v2/pre-publish-gate")
    gate_req = (ep_gate or {}).get("request_schema") or {}
    gate_props = gate_req.get("properties") or {}
    if gate_req.get("required") != ["html_text", "markdown_text"]:
        errors.append(
            f"POST /v2/pre-publish-gate required={gate_req.get('required')!r} (expected ['html_text', 'markdown_text'])"
        )
    for k in ("approval_id", "target_ref", "human_review"):
        if k not in gate_props:
            errors.append(f"POST /v2/pre-publish-gate missing optional request property {k!r}")
    if "human_review" in gate_props and isinstance(gate_props["human_review"], dict):
        hr_props = gate_props["human_review"].get("properties") or {}
        for k in ("approval_id", "approved_by", "approved_at", "target_ref"):
            if k not in hr_props:
                errors.append(f"POST /v2/pre-publish-gate human_review.properties missing {k!r}")

    ep_ready = _find_endpoint(spec, "GET", "/v2/system-readiness")
    if (ep_ready or {}).get("summary") != READINESS_SUMMARY:
        errors.append(f"GET /v2/system-readiness summary drift: {(ep_ready or {}).get('summary')!r}")

    for tbl in (spec.get("database_postgresql_schema") or {}).get("tables") or []:
        for c in tbl.get("columns") or []:
            if isinstance(c, dict) and "type" in c:
                errors.append(f"DB {tbl.get('table_name')}.{c.get('name')} uses 'type' instead of 'sql_type'")
            if isinstance(c, dict) and "sql_type" not in c:
                errors.append(f"DB {tbl.get('table_name')}.{c.get('name')} missing 'sql_type'")

    vrr = _find_table(spec, "validation_rules_registry")
    if vrr is not None:
        if vrr.get("v3_tier_mapping") != V48_TIER_MAPPING:
            errors.append("DB validation_rules_registry.v3_tier_mapping mismatch")
        rt_col = next((c for c in vrr.get("columns") or [] if c.get("name") == "rule_type"), {})
        if "list_len_range" not in str(rt_col.get("check") or ""):
            errors.append("DB validation_rules_registry.rule_type check missing list_len_range")
        if "list_len_range" not in str((vrr.get("check_constraints") or [""])[0]):
            errors.append("DB validation_rules_registry.check_constraints[0] missing list_len_range")

    bj = next(
        (c for c in (spec.get("excel_workbook_63col_schema") or {}).get("columns") or [] if c.get("column_letter") == "BJ"),
        {},
    )
    if bj.get("description") != BJ_TIER_DESC:
        errors.append(f"Excel Col BJ description mismatch: {bj.get('description')!r}")

    # 5. Core invariants
    if len(spec.get("columns") or []) != 60:
        errors.append(f"Expected 60 active columns, got {len(spec.get('columns') or [])}")
    if len(spec.get("retired_columns") or []) != 176:
        errors.append(f"Expected 176 retired columns, got {len(spec.get('retired_columns') or [])}")
    if len((spec.get("excel_workbook_63col_schema") or {}).get("columns") or []) != 63:
        errors.append("Expected 63 Excel columns")
    if len((spec.get("database_postgresql_schema") or {}).get("tables") or []) != 10:
        errors.append("Expected 10 DB tables")
    if len((spec.get("cloudrun_http_api_schemas") or {}).get("endpoints") or []) != 36:
        errors.append("Expected 36 Cloud Run HTTP endpoints")

    for section in (
        "columns",
        "five_agent_langfuse_approval_flow",
        "archetype_and_vertical_skeleton_playbooks",
        "langflow_v2_10node_graph_schema",
        "spec_json_schema",
    ):
        sec_hits = _CONCRETE_MODEL_RE.findall(json.dumps(spec.get(section)))
        if sec_hits:
            errors.append(f"Concrete model ID leak in {section}: {sorted(set(sec_hits))[:5]}")

    legacy_hits = _FORBIDDEN_LEGACY_VENDOR_RE.findall(full_text)
    if legacy_hits:
        errors.append(f"Forbidden legacy vendor ID in spec: {sorted(set(legacy_hits))[:5]}")

    if "${GCP_PROJECT}" not in full_text or "${GCS_ASSETS_BUCKET}" not in full_text:
        errors.append("Missing parameterized ${GCP_PROJECT} or ${GCS_ASSETS_BUCKET}")

    return errors


def _resolve_targets(paths: list[str] | None) -> list[Path]:
    raw = [Path(p) for p in paths] if paths else DEFAULT_TARGETS
    seen: set[Path] = set()
    out: list[Path] = []
    for p in raw:
        rp = p.resolve()
        if rp not in seen and p.exists():
            seen.add(rp)
            out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch and strictly validate Enterprise Waterfall v4.8 spec JSON.")
    ap.add_argument("--path", action="append", help="Target JSON file (repeatable). Defaults to canonical v4.8 outputs.")
    ap.add_argument("--check-only", action="store_true", help="Validate only without patching or writing.")
    ap.add_argument("--no-write", action="store_true", help="Compute patch and validate in memory without writing.")
    args = ap.parse_args()

    targets = _resolve_targets(args.path)
    if not targets:
        print("ERROR: no target JSON files found", file=sys.stderr)
        return 1

    any_error = False
    for path in targets:
        spec = json.loads(path.read_text(encoding="utf-8"))
        if args.check_only:
            patched, changes = patch_spec(spec)
            repached, second_changes = patch_spec(patched)
            if second_changes or repached != patched:
                print(f"ERROR: patch not idempotent for {path}: {second_changes}", file=sys.stderr)
                any_error = True
                continue
            errs = validate_spec(spec)
            drift = bool(changes) or patched != spec
            status = "PASS" if (not errs and not drift) else "FAIL"
            print(f"[{status}] {path} (check-only) | pending_changes={len(changes)} | errors={len(errs)}")
            for c in changes:
                print(f"  pending: {c}")
            for e in errs:
                print(f"  ERROR: {e}", file=sys.stderr)
            if errs or drift:
                any_error = True
            continue
        patched, changes = patch_spec(spec)
        # Confirm idempotency
        repached, second_changes = patch_spec(patched)
        if second_changes or repached != patched:
            print(f"ERROR: patch not idempotent for {path}: {second_changes}", file=sys.stderr)
            any_error = True
            continue
        if not args.no_write and changes:
            path.write_text(json.dumps(patched, indent=2, ensure_ascii=False), encoding="utf-8")

        errs = validate_spec(patched)
        status = "PASS" if not errs else "FAIL"
        print(f"[{status}] {path} | changes={len(changes)} | errors={len(errs)}")
        for c in changes:
            print(f"  changed: {c}")
        for e in errs:
            print(f"  ERROR: {e}", file=sys.stderr)
        if errs:
            any_error = True

    return 1 if any_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
