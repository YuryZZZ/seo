#!/usr/bin/env python3
"""
Export the turnkey 5-Model Self-Improving Council Langflow v2 Flow JSON
and Adapter Contract JSON directly from five_model_council_config_v2.json.

Generates:
  1. data/imports/enterprise_v2/langflow_5model_council_contract.json
  2. data/imports/enterprise_v2/langflow_v2_5model_council_flow.json

Topology (strictly left-to-right, 100% subject-independent, env-placeholder driven,
0 hardcoded URLs, 0 secrets, 0 hardcoded model IDs, text-only / defer_media=true):
  Column x=0:
    - C0_Field_Spec_Schema_Sampler
  Column x=420 (parallel 5-model fan-out):
    - C1_Slot_Claude            (slot_id=claude,          env=${COUNCIL_MODEL_CLAUDE})
    - C2_Slot_OpenAI            (slot_id=openai,          env=${COUNCIL_MODEL_OPENAI})
    - C3_Slot_Vertex_Gemini     (slot_id=vertex_gemini,   env=${COUNCIL_MODEL_GEMINI})
    - C4_Slot_Qwen_Token_Plan   (slot_id=qwen_token_plan, env=${COUNCIL_MODEL_QWEN})
    - C5_Slot_Chinese_LLM       (slot_id=chinese_llm,     env=${COUNCIL_MODEL_CHINESE})
  Column x=1260:
    - C6_Consensus_Merge
  Column x=1470:
    - C7_Schema_Dag_Audit
  Column x=1575:
    - C8_Self_Healing_Repair
  Column x=1680:
    - C9_Langfuse_SelfCheck_Promote

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import re
from pathlib import Path
from typing import Any

from export_langflow_v2_7stage_flow import (
    FORBIDDEN_INDUSTRY_BIAS_RE,
    FORBIDDEN_LITERAL_RE,
    FORBIDDEN_MODEL_KEYS,
    FORBIDDEN_MODEL_LITERAL_RE,
    _build_edge,
    _code_field,
    _find_forbidden_keys,
    _template_field,
)

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DEFAULT_DATA_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"

ARCHITECTURE_VERSION = "4.8.17"
CONTRACT_VERSION = "2026.12-v4.8.17"

FORBIDDEN_STRICT_RE = re.compile(
    r"legalai-|fish[\.\- ]audio|elevenlabs|qwen3|qwen-|gemini-|kimi-|claude-opus|gpt-6",
    re.IGNORECASE,
)

FORBIDDEN_MEDIA_KEY_NAMES = frozenset({
    "image_base64",
    "audio_base64",
    "video_base64",
    "media_bytes",
    "binary_media",
    "rendered_media_url",
    "signed_media_url",
    "fish_audio",
    "mp3_bytes",
    "mp4_bytes",
    "wav_bytes",
    "image_bytes",
    "video_bytes",
    "audio_bytes",
    "rendered_asset_bytes",
})

EXPECTED_SLOT_IDS = [
    "claude",
    "openai",
    "vertex_gemini",
    "qwen_token_plan",
    "chinese_llm",
]

EXPECTED_STAGE_IDS = [
    "S1_INDEPENDENT_RESEARCH",
    "S2_CROSS_CRITIQUE",
    "S3_CONSENSUS_MERGE",
    "S4_SCHEMA_AND_DAG_AUDIT",
    "S5_SELF_HEALING_REPAIR",
    "S6_LANGFUSE_SELF_CHECK_PROMOTE",
]

SLOT_NODE_SPECS: list[dict[str, Any]] = [
    {
        "node_id": "C1_Slot_Claude",
        "slot_id": "claude",
        "vendor": "anthropic",
        "provider": "anthropic",
        "display_name": "C1 - Slot 1: Claude (Anthropic)",
        "env_model_key": "COUNCIL_MODEL_CLAUDE",
        "template_field": "claude_proposal",
        "output_name": "proposal_package",
        "target_field_name": "claude_proposal",
        "handoff_field": "claude_proposal",
        "y": 0,
        "role": "deep_structure_and_legal_precision_researcher",
        "icon": "bot",
    },
    {
        "node_id": "C2_Slot_OpenAI",
        "slot_id": "openai",
        "vendor": "openai",
        "provider": "openai",
        "display_name": "C2 - Slot 2: OpenAI",
        "env_model_key": "COUNCIL_MODEL_OPENAI",
        "template_field": "openai_proposal",
        "output_name": "proposal_package",
        "target_field_name": "openai_proposal",
        "handoff_field": "openai_proposal",
        "y": 680,
        "role": "schema_contract_and_structured_reasoning_researcher",
        "icon": "bot",
    },
    {
        "node_id": "C3_Slot_Vertex_Gemini",
        "slot_id": "vertex_gemini",
        "vendor": "google_vertex",
        "provider": "gemini",
        "display_name": "C3 - Slot 3: Vertex AI Gemini",
        "env_model_key": "COUNCIL_MODEL_GEMINI",
        "template_field": "gemini_proposal",
        "output_name": "proposal_package",
        "target_field_name": "gemini_proposal",
        "handoff_field": "gemini_proposal",
        "y": 1360,
        "role": "subject_independence_and_multi_stage_architecture_researcher",
        "icon": "sparkles",
    },
    {
        "node_id": "C4_Slot_Qwen_Token_Plan",
        "slot_id": "qwen_token_plan",
        "vendor": "alibaba_qwen_token_plan",
        "provider": "qwen_token_plan",
        "display_name": "C4 - Slot 4: Qwen Token Plan",
        "env_model_key": "COUNCIL_MODEL_QWEN",
        "template_field": "qwen_proposal",
        "output_name": "proposal_package",
        "target_field_name": "qwen_proposal",
        "handoff_field": "qwen_proposal",
        "y": 2040,
        "role": "commercial_intent_and_b2b_buyer_journey_researcher",
        "icon": "bot",
    },
    {
        "node_id": "C5_Slot_Chinese_LLM",
        "slot_id": "chinese_llm",
        "vendor": "zhipu_glm",
        "provider": "chinese_llm",
        "display_name": "C5 - Slot 5: Chinese Frontier LLM",
        "env_model_key": "COUNCIL_MODEL_CHINESE",
        "template_field": "chinese_proposal",
        "output_name": "proposal_package",
        "target_field_name": "chinese_proposal",
        "handoff_field": "chinese_proposal",
        "y": 2720,
        "role": "skeptical_edge_case_and_factual_consistency_researcher",
        "icon": "bot",
    },
]


def _sanitize_dialect(dialect: str) -> str:
    d = (dialect or "").strip().lower()
    if "2020-12" in d:
        return "draft_2020_12"
    if "draft-07" in d or "draft/07" in d:
        return "draft_07"
    return "draft_2020_12"


def _sanitize_slot(slot: dict[str, Any]) -> dict[str, Any]:
    env_key = str(slot["env_model_key"])
    fallback_models = slot.get("fallback_models") or []
    return {
        "slot_id": str(slot["slot_id"]),
        "vendor": str(slot["vendor"]),
        "provider": str(slot["provider"]),
        "display_name": str(slot["display_name"]),
        "weight": float(slot.get("weight", 1.0)),
        "env_model_key": env_key,
        "fallback_env_keys": [
            f"{env_key}_FALLBACK_{idx + 1}" for idx in range(len(fallback_models))
        ],
        "fallback_count": len(fallback_models),
        "supports_prompt_caching": bool(slot.get("supports_prompt_caching", False)),
        "role": str(slot.get("role", "independent_researcher")),
        "temperature": float(slot.get("temperature", 0.2)),
        "max_tokens": int(slot.get("max_tokens", 4096)),
        "thinking": str(slot.get("thinking", "medium")),
    }


def _sanitize_stage(stage: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "stage_id": str(stage["stage_id"]),
        "name": str(stage.get("name", "")),
        "execution_mode": str(stage.get("execution_mode", "")),
        "output": str(stage.get("output", "")),
    }
    fan_out = stage.get("fan_out")
    if isinstance(fan_out, list) and fan_out:
        out["fan_out"] = [str(x) for x in fan_out]
    return out


def build_contract(data_dir: Path | None = None) -> dict[str, Any]:
    """Build the sanitized adapter contract from five_model_council_config_v2.json."""
    d_dir = data_dir or DEFAULT_DATA_DIR
    config = json.loads(
        (d_dir / "five_model_council_config_v2.json").read_text(encoding="utf-8")
    )
    field_library = json.loads(
        (d_dir / "field_library_v2.json").read_text(encoding="utf-8")
    )
    if isinstance(field_library, dict):
        field_library = field_library.get("fields", [])
    active_fields = [f for f in field_library if f.get("is_active")]
    stage_counts: dict[str, int] = {}
    for f in active_fields:
        lvl_raw = f.get("waterfall_level") or f.get("level")
        if lvl_raw is None:
            m_id = re.match(r"^L(\d+)", str(f.get("field_id") or ""))
            lvl_raw = m_id.group(1) if m_id else 0
        lvl = f"L{lvl_raw}"
        stage_counts[lvl] = stage_counts.get(lvl, 0) + 1

    raw_schema_contract = dict(config.get("schema_contract") or {})
    raw_schema_contract["dialect"] = _sanitize_dialect(
        str(raw_schema_contract.get("dialect") or config.get("schema_dialect") or "")
    )

    slots = [_sanitize_slot(s) for s in config.get("vendor_slots") or []]
    stages = [_sanitize_stage(s) for s in config.get("protocol_stages") or []]

    dag_rules = copy.deepcopy(config.get("left_to_right_dag_rules") or {})
    langfuse_cfg = copy.deepcopy(config.get("langfuse") or {})
    self_healing_cfg = copy.deepcopy(config.get("self_healing") or {})

    return {
        "architecture_version": ARCHITECTURE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "council_name": str(config.get("name", "waterfall_v2_five_model_self_improving_council")),
        "description": str(config.get("description", "")),
        "target_gcp_project_env": str(config.get("target_gcp_project_env", "${GCP_PROJECT}")),
        "target_gcp_region": str(config.get("target_gcp_region", "${GCP_REGION}")),
        "defer_media": bool(config.get("defer_media", True)),
        "text_only": bool(config.get("text_only", True)),
        "never_fail_guard": bool(config.get("never_fail_guard", True)),
        "min_vendor_slots_required": int(config.get("min_vendor_slots_required", 3)),
        "min_consensus_score": float(config.get("min_consensus_score", 0.8)),
        "min_approval_score": float(config.get("min_approval_score", 0.9)),
        "prompt_name_template": str(config.get("prompt_name_template", "")),
        "trace_name_template": str(config.get("trace_name_template", "")),
        "vendor_slots": slots,
        "protocol_stages": stages,
        "schema_contract": raw_schema_contract,
        "left_to_right_dag_rules": dag_rules,
        "langfuse": langfuse_cfg,
        "self_healing": self_healing_cfg,
        "active_field_count": len(active_fields),
        "total_library_fields": len(field_library),
        "stage_field_counts": stage_counts,
        "authoritative_field_library": "data/imports/enterprise_v2/field_library_v2.json",
        "orchestrator": {
            "runtime_script": "scripts/run_5model_consensus.py",
            "target_service": "seo-waterfall-v2-runner",
            "flow_platform": "langflow-v2",
            "node_count": 10,
            "edge_count": 13,
            "columns_x": {
                "C0_Field_Spec_Schema_Sampler": 0,
                "slots_column": 640,
                "C6_Consensus_Merge": 1360,
                "C7_Schema_Dag_Audit": 2000,
                "C8_Self_Healing_Repair": 2640,
                "C9_Langfuse_SelfCheck_Promote": 3280,
            },
        },
        "env_placeholders": {
            "GCP_PROJECT": "Target GCP project ID (env-injected, non-legalai project)",
            "GCP_REGION": "Target GCP region (env-injected)",
            "LLM_PROXY_URL": "Frontier LLM proxy base URL (env-injected)",
            "LLM_PROXY_API_KEY": "Frontier LLM proxy bearer token (Secret Manager env-injected)",
            "COUNCIL_MODEL_CLAUDE": "Primary Claude model env var for slot 1",
            "COUNCIL_MODEL_OPENAI": "Primary OpenAI model env var for slot 2",
            "COUNCIL_MODEL_GEMINI": "Primary Vertex Gemini model env var for slot 3",
            "COUNCIL_MODEL_QWEN": "Primary Qwen Token Plan model env var for slot 4",
            "COUNCIL_MODEL_CHINESE": "Primary Chinese frontier LLM env var for slot 5",
            "LANGFUSE_HOST": "Langfuse host URL (env-injected)",
            "LANGFUSE_PUBLIC_KEY": "Langfuse public key (Secret Manager env-injected)",
            "LANGFUSE_SECRET_KEY": "Langfuse secret key (Secret Manager env-injected)",
            "FIELD_LIBRARY_PATH": "Path to authoritative field_library_v2.json",
            "SEO_WATERFALL_V2_URL": "Waterfall v2 Cloud Run service URL (env-injected)",
            "SEO_WATERFALL_V2_AUTH_TOKEN": "Waterfall v2 bearer/OIDC token (Secret Manager env-injected)",
        },
        "council_nodes": [
            {
                "node_id": "C0_Field_Spec_Schema_Sampler",
                "node_type": "WaterfallV2CouncilFieldSpecNode",
                "column_x": 0,
                "role": "field_spec_and_schema_sampler",
                "stage_id": "S1_INDEPENDENT_RESEARCH",
            },
            *[
                {
                    "node_id": s["node_id"],
                    "node_type": "WaterfallV2CouncilSlotNode",
                    "column_x": 640,
                    "slot_id": s["slot_id"],
                    "vendor": s["vendor"],
                    "provider": s["provider"],
                    "env_model_key": s["env_model_key"],
                    "role": s["role"],
                    "stage_id": "S1_INDEPENDENT_RESEARCH",
                }
                for s in SLOT_NODE_SPECS
            ],
            {
                "node_id": "C6_Consensus_Merge",
                "node_type": "WaterfallV2CouncilConsensusMergeNode",
                "column_x": 1360,
                "role": "weighted_consensus_merge",
                "stage_id": "S3_CONSENSUS_MERGE",
            },
            {
                "node_id": "C7_Schema_Dag_Audit",
                "node_type": "WaterfallV2CouncilSchemaDagAuditNode",
                "column_x": 2000,
                "role": "draft_2020_12_and_dag_audit",
                "stage_id": "S4_SCHEMA_AND_DAG_AUDIT",
            },
            {
                "node_id": "C8_Self_Healing_Repair",
                "node_type": "WaterfallV2CouncilSelfHealingRepairNode",
                "column_x": 2640,
                "role": "deterministic_self_healing_repair",
                "stage_id": "S5_SELF_HEALING_REPAIR",
            },
            {
                "node_id": "C9_Langfuse_SelfCheck_Promote",
                "node_type": "WaterfallV2CouncilLangfuseGateNode",
                "column_x": 3280,
                "role": "langfuse_selfcheck_and_promotion_gate",
                "stage_id": "S6_LANGFUSE_SELF_CHECK_PROMOTE",
            },
        ],
    }


# ---------------------------------------------------------------------------
# Embedded Langflow v2 Component codes (stdlib + Langflow v2 IO, never fail)
# Assembled from modular council_v2 enterprise component specifications.
# ---------------------------------------------------------------------------
import sys as _sys

if str(SCRIPT_DIR) not in _sys.path:
    _sys.path.insert(0, str(SCRIPT_DIR))

from council_v2.c0_sampler_spec import build_c0_component_code
from council_v2.c6_consensus_spec import build_c6_component_code
from council_v2.c7_audit_spec import build_c7_component_code
from council_v2.c8_repair_spec import build_c8_component_code
from council_v2.c9_langfuse_gate_spec import build_c9_component_code
from council_v2.embedded_catalog import build_embedded_catalog_hex
from council_v2.slot_researcher_spec import build_slot_component_code

_EMBEDDED_CATALOG_HEX: str = build_embedded_catalog_hex(DEFAULT_DATA_DIR)

C0_COMPONENT_CODE: str = build_c0_component_code(_EMBEDDED_CATALOG_HEX)
SLOT_COMPONENT_CODE: str = build_slot_component_code()
CONSENSUS_COMPONENT_CODE: str = build_c6_component_code()
AUDIT_COMPONENT_CODE: str = build_c7_component_code(_EMBEDDED_CATALOG_HEX)
REPAIR_COMPONENT_CODE: str = build_c8_component_code(_EMBEDDED_CATALOG_HEX)
LANGFUSE_COMPONENT_CODE: str = build_c9_component_code()


# ---------------------------------------------------------------------------
# Langflow v2 Node Builders (10 nodes: C0 + 5 parallel slots + C6..C9)
# ---------------------------------------------------------------------------
def _make_node(
    *,
    node_id: str,
    node_type: str,
    x: int,
    y: int,
    display_name: str,
    description: str,
    icon: str,
    output_name: str,
    output_display_name: str,
    output_method: str,
    field_order: list[str],
    template: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "type": "genericNode",
        "position": {"x": x, "y": y},
        "data": {
            "id": node_id,
            "type": node_type,
            "node": {
                "display_name": display_name,
                "description": description,
                "icon": icon,
                "base_classes": ["Data"],
                "outputs": [
                    {
                        "types": ["Data"],
                        "selected": "Data",
                        "name": output_name,
                        "display_name": output_display_name,
                        "method": output_method,
                    }
                ],
                "field_order": field_order,
                "template": template,
                "metadata": metadata or {},
            },
        },
    }


def _data_handle_template_field(
    *,
    name: str,
    display_name: str,
    info: str = "",
    required: bool = True,
) -> dict[str, Any]:
    """Build a Langflow v2 Data-handle template field (type='other', HandleInput)."""
    field = _template_field(
        field_type="other",
        name=name,
        display_name=display_name,
        value="",
        required=required,
        input_types=["Data"],
        info=info,
    )
    field["_input_type"] = "HandleInput"
    return field


def _build_c0_node(contract: dict[str, Any]) -> dict[str, Any]:
    node_id = "C0_Field_Spec_Schema_Sampler"
    node_type = "WaterfallV2CouncilFieldSpecNode"
    field_order = ["input_value", "field_id", "field_library_path", "field_spec_json", "defer_media"]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(C0_COMPONENT_CODE),
        "input_value": _template_field(
            field_type="str",
            name="input_value",
            display_name="Runtime Input / Field ID or JSON",
            value="",
            required=False,
            info="Optional runtime input_value override (field_id like L2-101 or inline spec JSON).",
        ),
        "field_id": _template_field(
            field_type="str",
            name="field_id",
            display_name="Field ID",
            value="L1-000",
            info="Target active field ID from field_library_v2.json.",
        ),
        "field_library_path": _template_field(
            field_type="str",
            name="field_library_path",
            display_name="Field Library Path",
            value="${FIELD_LIBRARY_PATH}",
            info="Env placeholder resolved from FIELD_LIBRARY_PATH.",
        ),
        "field_spec_json": _template_field(
            field_type="str",
            name="field_spec_json",
            display_name="Optional Inline Field Spec JSON",
            value="",
            required=False,
            multiline=True,
            info="Optional JSON override for a pre-loaded field spec.",
        ),
        "defer_media": _template_field(
            field_type="bool",
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
            info="Text-only council execution; binary media generation is deferred.",
        ),
    }
    return _make_node(
        node_id=node_id,
        node_type=node_type,
        x=0,
        y=280,
        display_name="C0 - Field Spec & Schema Sampler",
        description=contract["council_nodes"][0].get(
            "description",
            "Leftmost council node loading authoritative field spec, Draft 2020-12 schema, dynamic prompt, depends_on DAG and defer_media/text_only flags.",
        ),
        icon="file-json",
        output_name="field_spec_package",
        output_display_name="Field Spec Package",
        output_method="build_field_spec",
        field_order=field_order,
        template=template,
        metadata={
            "stage_id": "S1_INDEPENDENT_RESEARCH",
            "role": "field_spec_and_schema_sampler",
            "defer_media": True,
            "text_only": True,
            "active_field_count": contract["active_field_count"],
        },
    )


def _build_slot_node(spec: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    field_order = [
        "field_spec_package",
        "slot_id",
        "vendor",
        "provider",
        "env_model_key",
        "proxy_url",
        "proxy_api_key",
        "role",
        "temperature",
        "max_tokens",
        "dry_run",
        "defer_media",
    ]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(SLOT_COMPONENT_CODE),
        "field_spec_package": _data_handle_template_field(
            name="field_spec_package",
            display_name="Field Spec Package In",
            required=True,
            info="Data input from C0_Field_Spec_Schema_Sampler.field_spec_package.",
        ),
        "slot_id": _template_field(
            field_type="str",
            name="slot_id",
            display_name="Slot ID",
            value=spec["slot_id"],
            advanced=True,
        ),
        "vendor": _template_field(
            field_type="str",
            name="vendor",
            display_name="Vendor",
            value=spec["vendor"],
            advanced=True,
        ),
        "provider": _template_field(
            field_type="str",
            name="provider",
            display_name="Provider Route",
            value=spec["provider"],
            advanced=True,
        ),
        "env_model_key": _template_field(
            field_type="str",
            name="env_model_key",
            display_name="Model Env Key Placeholder",
            value="${" + spec["env_model_key"] + "}",
            advanced=True,
            info="Resolved from process env; zero hardcoded model IDs.",
        ),
        "proxy_url": _template_field(
            field_type="str",
            name="proxy_url",
            display_name="LLM Proxy URL",
            value="${LLM_PROXY_URL}",
            info="Env placeholder resolved from LLM_PROXY_URL.",
        ),
        "proxy_api_key": _template_field(
            field_type="str",
            name="proxy_api_key",
            display_name="LLM Proxy API Key",
            value="${LLM_PROXY_API_KEY}",
            required=False,
            password=True,
            info="Optional Secret Manager env placeholder LLM_PROXY_API_KEY.",
        ),
        "role": _template_field(
            field_type="str",
            name="role",
            display_name="Slot Research Role",
            value=spec["role"],
            advanced=True,
        ),
        "temperature": _template_field(
            field_type="float",
            name="temperature",
            display_name="Temperature",
            value=0.2,
            advanced=True,
        ),
        "max_tokens": _template_field(
            field_type="int",
            name="max_tokens",
            display_name="Max Tokens",
            value=4096,
            advanced=True,
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run (Deterministic, No Network)",
            value=True,
        ),
        "defer_media": _template_field(
            field_type="bool",
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
            info="Text-only council execution; binary media generation is deferred.",
        ),
    }
    return _make_node(
        node_id=spec["node_id"],
        node_type="WaterfallV2CouncilSlotNode",
        x=int(contract["orchestrator"]["columns_x"]["slots_column"]),
        y=int(spec["y"]),
        display_name=spec["display_name"],
        description=(
            "Parallel independent research slot node (slot_id="
            + spec["slot_id"]
            + "). Resolves model strictly from env placeholder and emits a deterministic fallback proposal on any failure."
        ),
        icon=spec["icon"],
        output_name="proposal_package",
        output_display_name="Proposal Package",
        output_method="build_proposal",
        field_order=field_order,
        template=template,
        metadata={
            "stage_id": "S1_INDEPENDENT_RESEARCH",
            "slot_id": spec["slot_id"],
            "vendor": spec["vendor"],
            "provider": spec["provider"],
            "env_model_key": spec["env_model_key"],
            "defer_media": True,
            "text_only": True,
        },
    )


def _build_consensus_node(contract: dict[str, Any]) -> dict[str, Any]:
    node_id = "C6_Consensus_Merge"
    field_order = [
        "claude_proposal",
        "openai_proposal",
        "gemini_proposal",
        "qwen_proposal",
        "chinese_proposal",
        "enable_live_cross_critique",
        "defer_media",
    ]
    proposal_specs = [
        ("claude_proposal", "Slot 1 Proposal", "C1_Slot_Claude"),
        ("openai_proposal", "Slot 2 Proposal", "C2_Slot_OpenAI"),
        ("gemini_proposal", "Slot 3 Proposal", "C3_Slot_Vertex_Gemini"),
        ("qwen_proposal", "Slot 4 Proposal", "C4_Slot_Qwen_Token_Plan"),
        ("chinese_proposal", "Slot 5 Proposal", "C5_Slot_Chinese_LLM"),
    ]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(CONSENSUS_COMPONENT_CODE),
    }
    for fname, dname, src_node in proposal_specs:
        template[fname] = _data_handle_template_field(
            name=fname,
            display_name=dname,
            required=True,
            info="Data input from " + src_node + ".proposal_package.",
        )
    template["enable_live_cross_critique"] = _template_field(
        field_type="bool",
        name="enable_live_cross_critique",
        display_name="Enable Live Stage S2 Cross-Critique",
        value=True,
        info="Executes parallel 5-vendor anonymized Stage S2 cross-critique when >=2 live vendor slots are active.",
    )
    template["defer_media"] = _template_field(
        field_type="bool",
        name="defer_media",
        display_name="Defer Media (Text-Only Mode)",
        value=True,
        info="Text-only council execution; binary media generation is deferred.",
    )
    return _make_node(
        node_id=node_id,
        node_type="WaterfallV2CouncilConsensusMergeNode",
        x=int(contract["orchestrator"]["columns_x"]["C6_Consensus_Merge"]),
        y=280,
        display_name="C6 - Consensus Merge (S3)",
        description=(
            "Consensus merge stage combining the five independent vendor proposals into a single "
            "highest-agreement structured proposal with vendor coverage scoring."
        ),
        icon="git-merge",
        output_name="merged_proposal",
        output_display_name="Merged Proposal",
        output_method="merge_proposals",
        field_order=field_order,
        template=template,
        metadata={
            "stage_id": "S3_CONSENSUS_MERGE",
            "role": "weighted_consensus_merge",
            "defer_media": True,
            "text_only": True,
            "min_consensus_score": contract["min_consensus_score"],
            "min_vendor_slots_required": contract["min_vendor_slots_required"],
        },
    )


def _build_audit_node(contract: dict[str, Any]) -> dict[str, Any]:
    node_id = "C7_Schema_Dag_Audit"
    field_order = ["merged_proposal", "defer_media"]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(AUDIT_COMPONENT_CODE),
        "merged_proposal": _data_handle_template_field(
            name="merged_proposal",
            display_name="Merged Proposal",
            required=True,
            info="Data input from C6_Consensus_Merge.merged_proposal.",
        ),
        "defer_media": _template_field(
            field_type="bool",
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
        ),
    }
    return _make_node(
        node_id=node_id,
        node_type="WaterfallV2CouncilSchemaDagAuditNode",
        x=int(contract["orchestrator"]["columns_x"]["C7_Schema_Dag_Audit"]),
        y=280,
        display_name="C7 - Schema, DAG & Prompt Audit (S4)",
        description=(
            "Draft 2020-12 schema conformance, depends_on DAG integrity, dynamic prompt placeholder "
            "and binary-media cleanliness audit stage."
        ),
        icon="shield-check",
        output_name="audit_report",
        output_display_name="Audit Report",
        output_method="audit_merged_proposal",
        field_order=field_order,
        template=template,
        metadata={
            "stage_id": "S4_SCHEMA_AND_DAG_AUDIT",
            "role": "draft_2020_12_and_dag_audit",
            "defer_media": True,
            "text_only": True,
        },
    )


def _build_repair_node(contract: dict[str, Any]) -> dict[str, Any]:
    node_id = "C8_Self_Healing_Repair"
    field_order = ["audit_report", "defer_media"]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(REPAIR_COMPONENT_CODE),
        "audit_report": _data_handle_template_field(
            name="audit_report",
            display_name="Audit Report",
            required=True,
            info="Data input from C7_Schema_Dag_Audit.audit_report.",
        ),
        "defer_media": _template_field(
            field_type="bool",
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
        ),
    }
    return _make_node(
        node_id=node_id,
        node_type="WaterfallV2CouncilSelfHealingRepairNode",
        x=int(contract["orchestrator"]["columns_x"]["C8_Self_Healing_Repair"]),
        y=280,
        display_name="C8 - Self-Healing Repair (S5)",
        description=(
            "Deterministic self-healing repair stage with bounded retry attempts and a never-fail "
            "guard emitting a schema-valid repaired package even after repeated audit failures."
        ),
        icon="wrench",
        output_name="repaired_package",
        output_display_name="Repaired Package",
        output_method="repair_package",
        field_order=field_order,
        template=template,
        metadata={
            "stage_id": "S5_SELF_HEALING_REPAIR",
            "role": "deterministic_self_healing_repair",
            "defer_media": True,
            "text_only": True,
            "never_fail_guard": True,
        },
    )


def _build_langfuse_node(contract: dict[str, Any]) -> dict[str, Any]:
    node_id = "C9_Langfuse_SelfCheck_Promote"
    field_order = [
        "repaired_package",
        "langfuse_host",
        "langfuse_public_key",
        "langfuse_secret_key",
        "dry_run",
        "production_label_threshold",
        "min_live_vendor_quorum",
        "defer_media",
    ]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(LANGFUSE_COMPONENT_CODE),
        "repaired_package": _data_handle_template_field(
            name="repaired_package",
            display_name="Repaired Package",
            required=True,
            info="Data input from C8_Self_Healing_Repair.repaired_package.",
        ),
        "langfuse_host": _template_field(
            field_type="str",
            name="langfuse_host",
            display_name="Langfuse Host",
            value="${LANGFUSE_HOST}",
            info="Env placeholder resolved from LANGFUSE_HOST.",
        ),
        "langfuse_public_key": _template_field(
            field_type="str",
            name="langfuse_public_key",
            display_name="Langfuse Public Key",
            value="${LANGFUSE_PUBLIC_KEY}",
            required=False,
            password=True,
            info="Optional Secret Manager env placeholder LANGFUSE_PUBLIC_KEY.",
        ),
        "langfuse_secret_key": _template_field(
            field_type="str",
            name="langfuse_secret_key",
            display_name="Langfuse Secret Key",
            value="${LANGFUSE_SECRET_KEY}",
            required=False,
            password=True,
            info="Optional Secret Manager env placeholder LANGFUSE_SECRET_KEY.",
        ),
        "dry_run": _template_field(
            field_type="bool",
            name="dry_run",
            display_name="Dry Run",
            value=True,
        ),
        "production_label_threshold": _template_field(
            field_type="float",
            name="production_label_threshold",
            display_name="Promotion Threshold",
            value=0.9,
        ),
        "min_live_vendor_quorum": _template_field(
            field_type="int",
            name="min_live_vendor_quorum",
            display_name="Minimum Live Vendor Quorum",
            value=3,
            advanced=True,
            info="Minimum live vendor slots required to promote in live (dry_run=False) mode.",
        ),
        "defer_media": _template_field(
            field_type="bool",
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
            info="Text-only council execution; binary media generation is deferred.",
        ),
    }
    node = _make_node(
        node_id=node_id,
        node_type="WaterfallV2CouncilLangfuseGateNode",
        x=int(contract["orchestrator"]["columns_x"]["C9_Langfuse_SelfCheck_Promote"]),
        y=280,
        display_name="C9 - Langfuse Self-Check & Promote (S6)",
        description=(
            "Final Langfuse self-check, scoring and promotion gate with never-fail guard: records "
            "self-check scores and only promotes proposals meeting the configured threshold."
        ),
        icon="activity",
        output_name="selfcheck_and_promotion_record",
        output_display_name="Self-Check & Promotion Record",
        output_method="selfcheck_and_promote",
        field_order=field_order,
        template=template,
        metadata={
            "stage_id": "S6_LANGFUSE_SELF_CHECK_PROMOTE",
            "role": "langfuse_selfcheck_and_promotion_gate",
            "defer_media": True,
            "text_only": True,
            "never_fail_guard": True,
            "min_approval_score": contract["min_approval_score"],
        },
    )
    return node


# ---------------------------------------------------------------------------
# Flow assembly + strict validation
# ---------------------------------------------------------------------------
C0_NODE_ID = "C0_Field_Spec_Schema_Sampler"
C0_NODE_TYPE = "WaterfallV2CouncilFieldSpecNode"


def _encode_reactflow_handle(handle_obj: dict[str, Any]) -> str:
    """Encode handle dict exactly like Langflow 1.14 ReactFlow scapedJSONStringfy (fp)."""
    return json.dumps(handle_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).replace('"', "œ")


def _build_council_edge(
    *,
    edge_id: str,
    source_id: str,
    source_type: str,
    source_output_name: str,
    target_id: str,
    target_field_name: str,
    handoff_field: str,
    halt_on_hard_fail: bool = True,
) -> dict[str, Any]:
    """Build a Langflow 1.14 ReactFlow-compatible Data edge (type='other', œ-escaped handles)."""
    src_handle = {
        "dataType": source_type,
        "id": source_id,
        "name": source_output_name,
        "output_types": ["Data"],
    }
    tgt_handle = {
        "fieldName": target_field_name,
        "id": target_id,
        "inputTypes": ["Data"],
        "type": "other",
    }
    return {
        "id": edge_id,
        "source": source_id,
        "target": target_id,
        "sourceHandle": _encode_reactflow_handle(src_handle),
        "targetHandle": _encode_reactflow_handle(tgt_handle),
        "data": {
            "sourceHandle": src_handle,
            "targetHandle": tgt_handle,
            "handoff_field": handoff_field,
            "halt_on_hard_fail": halt_on_hard_fail,
        },
        "animated": False,
    }


def build_langflow_v2_flow(contract: dict[str, Any]) -> dict[str, Any]:
    """Assemble the 10-node / 13-edge left-to-right 5-model council Langflow v2 flow."""
    nodes: list[dict[str, Any]] = [
        _build_c0_node(contract),
        *[_build_slot_node(spec, contract) for spec in SLOT_NODE_SPECS],
        _build_consensus_node(contract),
        _build_audit_node(contract),
        _build_repair_node(contract),
        _build_langfuse_node(contract),
    ]
    # Center C0 and C6..C9 vertically at y=1360 (aligned with middle slot C3)
    for n in nodes:
        if n["id"] in ("C0_Field_Spec_Schema_Sampler", "C6_Consensus_Merge", "C7_Schema_Dag_Audit", "C8_Self_Healing_Repair", "C9_Langfuse_SelfCheck_Promote"):
            n["position"]["y"] = 1360

    edges: list[dict[str, Any]] = []
    for idx, spec in enumerate(SLOT_NODE_SPECS, start=1):
        edges.append(
            _build_council_edge(
                edge_id=f"edge-C0-to-C{idx}",
                source_id=C0_NODE_ID,
                source_type=C0_NODE_TYPE,
                source_output_name="field_spec_package",
                target_id=spec["node_id"],
                target_field_name="field_spec_package",
                handoff_field="field_spec",
                halt_on_hard_fail=True,
            )
        )
    for idx, spec in enumerate(SLOT_NODE_SPECS, start=1):
        edges.append(
            _build_council_edge(
                edge_id=f"edge-C{idx}-to-C6",
                source_id=spec["node_id"],
                source_type="WaterfallV2CouncilSlotNode",
                source_output_name="proposal_package",
                target_id="C6_Consensus_Merge",
                target_field_name=spec["template_field"],
                handoff_field=spec["handoff_field"],
                halt_on_hard_fail=True,
            )
        )
    edges.append(
        _build_council_edge(
            edge_id="edge-C6-to-C7",
            source_id="C6_Consensus_Merge",
            source_type="WaterfallV2CouncilConsensusMergeNode",
            source_output_name="merged_proposal",
            target_id="C7_Schema_Dag_Audit",
            target_field_name="merged_proposal",
            handoff_field="merged_proposal",
            halt_on_hard_fail=True,
        )
    )
    edges.append(
        _build_council_edge(
            edge_id="edge-C7-to-C8",
            source_id="C7_Schema_Dag_Audit",
            source_type="WaterfallV2CouncilSchemaDagAuditNode",
            source_output_name="audit_report",
            target_id="C8_Self_Healing_Repair",
            target_field_name="audit_report",
            handoff_field="audit_report",
            halt_on_hard_fail=True,
        )
    )
    edges.append(
        _build_council_edge(
            edge_id="edge-C8-to-C9",
            source_id="C8_Self_Healing_Repair",
            source_type="WaterfallV2CouncilSelfHealingRepairNode",
            source_output_name="repaired_package",
            target_id="C9_Langfuse_SelfCheck_Promote",
            target_field_name="repaired_package",
            handoff_field="repaired_package",
            halt_on_hard_fail=True,
        )
    )

    return {
        "id": "enterprise-waterfall-v2-5model-council-flow",
        "name": "Enterprise Waterfall v2 - 5-Model Self-Improving Council (Text-Only, Defer Media)",
        "description": (
            "10-node, 13-edge left-to-right Langflow v2 flow orchestrating a 5-model multi-vendor "
            "self-improving council (Claude, OpenAI, Vertex Gemini, Qwen Token Plan, Chinese LLM) "
            "across six stages: independent research, cross-critique, consensus merge, Draft 2020-12 "
            "schema and DAG audit, deterministic self-healing repair, and Langfuse self-check "
            "promotion gate. Strictly text-only (defer_media=true) with zero hardcoded URLs, "
            "secrets, or model IDs, and a never-fail guard at every node."
        ),
        "endpoint_name": "enterprise-waterfall-v2-5model-council",
        "is_component": False,
        "last_tested_version": "2.0.0",
        "tags": [
            "enterprise-waterfall-v3",
            "5-model-council",
            "self-improving",
            "langfuse-selfcheck",
            "draft-2020-12",
            "text-only",
            "langflow-v2",
            "leadenrich",
        ],
        "metadata": {
            "architecture_version": contract["architecture_version"],
            "contract_version": contract["contract_version"],
            "council_name": contract["council_name"],
            "subject_independent": True,
            "zero_hardcoded_model_ids": True,
            "defer_media": True,
            "text_only": True,
            "never_fail_guard": True,
            "active_field_count": contract["active_field_count"],
            "total_library_fields": contract["total_library_fields"],
            "stage_field_counts": contract["stage_field_counts"],
            "orchestrator": contract["orchestrator"],
            "contract_source": "data/imports/enterprise_v2/langflow_5model_council_contract.json",
            "env_placeholders": contract["env_placeholders"],
            "vendor_slots": contract["vendor_slots"],
            "protocol_stages": contract["protocol_stages"],
            "schema_contract": contract["schema_contract"],
            "left_to_right_dag_rules": contract["left_to_right_dag_rules"],
            "langfuse": contract["langfuse"],
            "self_healing": contract["self_healing"],
            "min_vendor_slots_required": contract["min_vendor_slots_required"],
            "min_consensus_score": contract["min_consensus_score"],
            "min_approval_score": contract["min_approval_score"],
        },
        "data": {
            "viewport": {"x": 0, "y": 0, "zoom": 0.65},
            "nodes": nodes,
            "edges": edges,
        },
    }


def _find_forbidden_media_keys(obj: Any, prefix: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k) in FORBIDDEN_MEDIA_KEY_NAMES:
                hits.append(f"{prefix}.{k}")
            hits.extend(_find_forbidden_media_keys(v, f"{prefix}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_forbidden_media_keys(item, f"{prefix}[{idx}]"))
    return hits


def validate_artifacts(contract: dict[str, Any], flow: dict[str, Any]) -> None:
    """Validate contract + flow invariants, syntax, DAG wiring, and zero-leak rules."""
    # Contract counts and invariants
    if int(contract.get("active_field_count", 0)) != 60:
        raise ValueError(
            f"Expected 60 active fields, got {contract.get('active_field_count')!r}"
        )
    stage_counts = contract.get("stage_field_counts") or {}
    if sum(int(v) for v in stage_counts.values()) != 60:
        raise ValueError(f"stage_field_counts does not sum to 60: {stage_counts}")
    if len(stage_counts) < 4:
        raise ValueError(f"Unexpected stage_field_counts: {stage_counts}")

    slots = contract.get("vendor_slots") or []
    if len(slots) != 5:
        raise ValueError(f"Expected 5 vendor_slots, got {len(slots)}")
    slot_ids = [s.get("slot_id") for s in slots]
    if slot_ids != EXPECTED_SLOT_IDS:
        raise ValueError(f"Slot IDs mismatch: {slot_ids} != {EXPECTED_SLOT_IDS}")

    stage_ids = [s.get("stage_id") for s in (contract.get("protocol_stages") or [])]
    for required_stage in EXPECTED_STAGE_IDS:
        if required_stage not in stage_ids:
            raise ValueError(f"Missing protocol stage: {required_stage}")

    for flag_name in ("defer_media", "text_only", "never_fail_guard"):
        if contract.get(flag_name) is not True:
            raise ValueError(f"contract[{flag_name!r}] must be True, got {contract.get(flag_name)!r}")
    if int(contract.get("min_vendor_slots_required", 0)) != 3:
        raise ValueError(
            f"min_vendor_slots_required must be 3, got {contract.get('min_vendor_slots_required')!r}"
        )
    if abs(float(contract.get("min_consensus_score", 0.0)) - 0.8) > 1e-6:
        raise ValueError(
            f"min_consensus_score must be 0.8, got {contract.get('min_consensus_score')!r}"
        )
    if abs(float(contract.get("min_approval_score", 0.0)) - 0.9) > 1e-6:
        raise ValueError(
            f"min_approval_score must be 0.9, got {contract.get('min_approval_score')!r}"
        )
    if "dialect" in (contract.get("schema_contract") or {}):
        if contract["schema_contract"]["dialect"] != "draft_2020_12":
            raise ValueError(
                f"schema_contract dialect must be draft_2020_12, got {contract['schema_contract']['dialect']!r}"
            )

    # Flow node/edge topology
    data = flow.get("data") or {}
    nodes = data.get("nodes") or []
    edges = data.get("edges") or []
    if len(nodes) != 10:
        raise ValueError(f"Expected 10 flow nodes, got {len(nodes)}")
    if len(edges) != 13:
        raise ValueError(f"Expected 13 flow edges, got {len(edges)}")
    if nodes[0].get("id") != C0_NODE_ID:
        raise ValueError(f"First node must be {C0_NODE_ID}, got {nodes[0].get('id')!r}")

    nodes_by_id: dict[str, dict[str, Any]] = {}
    for node in nodes:
        node_id = node["id"]
        nodes_by_id[node_id] = node
        inner = node["data"]["node"]
        template = inner["template"]
        output_names = {o["name"] for o in inner.get("outputs") or []}

        code = template["code"]["value"]
        ast.parse(code, filename=f"{node_id}.py")

        if "defer_media" not in template:
            raise ValueError(f"Node {node_id} missing defer_media template field")
        if template["defer_media"]["value"] is not True:
            raise ValueError(f"Node {node_id} defer_media must be True")
        if not output_names:
            raise ValueError(f"Node {node_id} has no outputs")
        if "field_order" not in inner or not inner["field_order"]:
            raise ValueError(f"Node {node_id} has empty field_order")

        for field_name, field_spec in template.items():
            if not isinstance(field_spec, dict):
                continue
            ftype = field_spec.get("type")
            if ftype == "Data":
                raise ValueError(
                    f"Node {node_id} field {field_name!r} uses invalid Langflow v2 field type 'Data'; "
                    "Data handles must use type='other', _input_type='HandleInput', input_types=['Data']"
                )
            if ftype == "other":
                if field_spec.get("_input_type") != "HandleInput":
                    raise ValueError(
                        f"Node {node_id} field {field_name!r} has type='other' without _input_type='HandleInput'"
                    )
                if field_spec.get("input_types") != ["Data"]:
                    raise ValueError(
                        f"Node {node_id} field {field_name!r} must declare input_types=['Data'], "
                        f"got {field_spec.get('input_types')!r}"
                    )
                if field_spec.get("list") is not False:
                    raise ValueError(
                        f"Node {node_id} field {field_name!r} Data handle must have list=False"
                    )
                if field_spec.get("value") != "":
                    raise ValueError(
                        f"Node {node_id} field {field_name!r} Data handle must have value='', "
                        f"got {field_spec.get('value')!r}"
                    )

    # Validate edges
    edge_ids: set[str] = set()
    for edge in edges:
        eid = edge["id"]
        if eid in edge_ids:
            raise ValueError(f"Duplicate edge id: {eid}")
        edge_ids.add(eid)
        src_id = edge["source"]
        tgt_id = edge["target"]
        if src_id not in nodes_by_id:
            raise ValueError(f"Edge {eid} source node missing: {src_id}")
        if tgt_id not in nodes_by_id:
            raise ValueError(f"Edge {eid} target node missing: {tgt_id}")
        src_node = nodes_by_id[src_id]
        tgt_node = nodes_by_id[tgt_id]
        if int(src_node["position"]["x"]) >= int(tgt_node["position"]["x"]):
            raise ValueError(
                f"Edge {eid} is not left-to-right: {src_id}.x={src_node['position']['x']} >= {tgt_id}.x={tgt_node['position']['x']}"
            )
        src_handle = json.loads(str(edge["sourceHandle"]).replace("œ", '"'))
        tgt_handle = json.loads(str(edge["targetHandle"]).replace("œ", '"'))
        if src_handle.get("id") != src_id:
            raise ValueError(f"Edge {eid} sourceHandle id mismatch: {src_handle.get('id')} != {src_id}")
        if tgt_handle.get("id") != tgt_id:
            raise ValueError(f"Edge {eid} targetHandle id mismatch: {tgt_handle.get('id')} != {tgt_id}")
        src_outputs = {o["name"] for o in src_node["data"]["node"].get("outputs") or []}
        if src_handle.get("name") not in src_outputs:
            raise ValueError(
                f"Edge {eid} source output {src_handle.get('name')!r} not in {src_outputs}"
            )
        tgt_field = tgt_handle.get("fieldName")
        tgt_template = tgt_node["data"]["node"]["template"]
        tgt_order = tgt_node["data"]["node"].get("field_order") or []
        if tgt_field not in tgt_template:
            raise ValueError(f"Edge {eid} target field {tgt_field!r} not in target template")
        if tgt_field not in tgt_order:
            raise ValueError(f"Edge {eid} target field {tgt_field!r} not in target field_order")
        tgt_field_spec = tgt_template[tgt_field]
        if tgt_field_spec.get("type") != "other" or tgt_field_spec.get("_input_type") != "HandleInput":
            raise ValueError(
                f"Edge {eid} target field {tgt_field!r} must be HandleInput (type='other'), "
                f"got type={tgt_field_spec.get('type')!r}, _input_type={tgt_field_spec.get('_input_type')!r}"
            )
        if tgt_handle.get("type") != tgt_field_spec.get("type"):
            raise ValueError(
                f"Edge {eid} targetHandle.type={tgt_handle.get('type')!r} does not match "
                f"template[{tgt_field!r}].type={tgt_field_spec.get('type')!r}"
            )

    # Forbidden keys and literal scans on both contract and flow
    for label, obj in (("contract", contract), ("flow", flow)):
        key_hits = _find_forbidden_keys(obj)
        if key_hits:
            raise ValueError(f"Forbidden model keys in {label}: {key_hits[:5]}")
        media_key_hits = _find_forbidden_media_keys(obj)
        if media_key_hits:
            raise ValueError(f"Forbidden media keys in {label}: {media_key_hits[:5]}")
        dumped = json.dumps(obj, ensure_ascii=False)
        for reg_name, reg in (
            ("FORBIDDEN_LITERAL_RE", FORBIDDEN_LITERAL_RE),
            ("FORBIDDEN_INDUSTRY_BIAS_RE", FORBIDDEN_INDUSTRY_BIAS_RE),
            ("FORBIDDEN_MODEL_LITERAL_RE", FORBIDDEN_MODEL_LITERAL_RE),
            ("FORBIDDEN_STRICT_RE", FORBIDDEN_STRICT_RE),
        ):
            match = reg.search(dumped)
            if match is not None:
                raise ValueError(f"{reg_name} hit in {label}: {match.group(0)!r}")


def export_all(data_dir: Path | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """Build, validate, and optionally write the 5-model council contract and flow JSON files."""
    d_dir = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    contract = build_contract(d_dir)
    flow = build_langflow_v2_flow(contract)
    validate_artifacts(contract, flow)

    contract_path = d_dir / "langflow_5model_council_contract.json"
    flow_path = d_dir / "langflow_v2_5model_council_flow.json"

    if not dry_run:
        d_dir.mkdir(parents=True, exist_ok=True)
        contract_path.write_text(
            json.dumps(contract, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        flow_path.write_text(
            json.dumps(flow, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return {
        "status": "ok",
        "architecture_version": ARCHITECTURE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "dry_run": bool(dry_run),
        "council_name": contract["council_name"],
        "active_field_count": contract["active_field_count"],
        "stage_field_counts": contract["stage_field_counts"],
        "flow_node_count": len(flow["data"]["nodes"]),
        "flow_edge_count": len(flow["data"]["edges"]),
        "zero_hardcoded_model_ids": True,
        "defer_media": True,
        "text_only": True,
        "never_fail_guard": True,
        "contract_path": str(contract_path),
        "flow_path": str(flow_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export 5-model self-improving council Langflow v2 flow and adapter contract JSON."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing five_model_council_config_v2.json and field_library_v2.json.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and print summary without writing files.",
    )
    args = parser.parse_args(argv)
    summary = export_all(data_dir=args.data_dir, dry_run=args.dry_run)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
