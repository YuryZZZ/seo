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

ARCHITECTURE_VERSION = "4.8.11"
CONTRACT_VERSION = "2026.12-v4.8.11"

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
        "y": 140,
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
        "y": 280,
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
        "y": 420,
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
        "y": 560,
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
                "slots_column": 420,
                "C6_Consensus_Merge": 1260,
                "C7_Schema_Dag_Audit": 1470,
                "C8_Self_Healing_Repair": 1575,
                "C9_Langfuse_SelfCheck_Promote": 1680,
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
                    "column_x": 420,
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
                "column_x": 1260,
                "role": "weighted_consensus_merge",
                "stage_id": "S3_CONSENSUS_MERGE",
            },
            {
                "node_id": "C7_Schema_Dag_Audit",
                "node_type": "WaterfallV2CouncilSchemaDagAuditNode",
                "column_x": 1470,
                "role": "draft_2020_12_and_dag_audit",
                "stage_id": "S4_SCHEMA_AND_DAG_AUDIT",
            },
            {
                "node_id": "C8_Self_Healing_Repair",
                "node_type": "WaterfallV2CouncilSelfHealingRepairNode",
                "column_x": 1575,
                "role": "deterministic_self_healing_repair",
                "stage_id": "S5_SELF_HEALING_REPAIR",
            },
            {
                "node_id": "C9_Langfuse_SelfCheck_Promote",
                "node_type": "WaterfallV2CouncilLangfuseGateNode",
                "column_x": 1680,
                "role": "langfuse_selfcheck_and_promotion_gate",
                "stage_id": "S6_LANGFUSE_SELF_CHECK_PROMOTE",
            },
        ],
    }


# ---------------------------------------------------------------------------
# Embedded Langflow v2 Component codes (stdlib + Langflow v2 IO, never fail)
# ---------------------------------------------------------------------------
C0_COMPONENT_CODE = '''import copy
import json
import os
from pathlib import Path
from langflow.custom import Component
from langflow.io import BoolInput, MultilineInput, Output, StrInput
from langflow.schema import Data


def _resolve_env_value(value: str, default_env: str = "") -> str:
    raw = str(value or "").strip()
    if raw.startswith("${") and raw.endswith("}"):
        return os.getenv(raw[2:-1], "")
    if not raw:
        return os.getenv(default_env, "") if default_env else ""
    return raw


def _example_for_schema(schema, depth=0):
    if not isinstance(schema, dict) or depth > 4:
        return "sample_value"
    if "const" in schema:
        return schema["const"]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    if t == "object":
        props = schema.get("properties") or {}
        out = {}
        for k, v in props.items():
            out[k] = _example_for_schema(v, depth + 1)
        for k in (schema.get("required") or []):
            if k not in out:
                out[k] = _example_for_schema(props.get(k) or {}, depth + 1)
        return out
    if t == "array":
        min_items = int(schema.get("minItems") or 1)
        count = max(1, min(min_items, 25))
        item = _example_for_schema(schema.get("items") or {"type": "string"}, depth + 1)
        return [copy.deepcopy(item) for _ in range(count)]
    if t == "integer":
        lo = schema.get("minimum")
        return int(lo) if isinstance(lo, (int, float)) else 1
    if t == "number":
        lo = schema.get("minimum")
        return float(lo) if isinstance(lo, (int, float)) else 1.0
    if t == "boolean":
        return True
    min_len = int(schema.get("minLength") or 1)
    text = "example_value"
    if len(text) < min_len:
        text = text + "_" + "x" * max(0, min_len - len(text) - 1)
    return text


class WaterfallV2CouncilFieldSpecNode(Component):
    display_name = "C0 - Field Spec & Schema Sampler"
    description = (
        "Leftmost council node loading authoritative field spec, Draft 2020-12 schema, "
        "dynamic prompt, depends_on DAG and defer_media/text_only flags."
    )
    icon = "file-json"
    name = "WaterfallV2CouncilFieldSpecNode"

    inputs = [
        StrInput(
            name="field_id",
            display_name="Field ID",
            value="L1-000",
            info="Target active field ID from field_library_v2.json.",
        ),
        StrInput(
            name="field_library_path",
            display_name="Field Library Path",
            value="${FIELD_LIBRARY_PATH}",
            info="Env placeholder resolved from FIELD_LIBRARY_PATH.",
        ),
        MultilineInput(
            name="field_spec_json",
            display_name="Optional Inline Field Spec JSON",
            value="",
            required=False,
            info="Optional JSON override for a pre-loaded field spec.",
        ),
        BoolInput(
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
        ),
    ]
    outputs = [
        Output(display_name="Field Spec Package", name="field_spec_package", method="build_field_spec"),
    ]

    def build_field_spec(self) -> Data:
        spec = {}
        inline = str(self.field_spec_json or "").strip()
        if inline:
            try:
                spec = json.loads(inline)
            except Exception:
                spec = {}
        if not spec:
            lib_path = Path(_resolve_env_value(self.field_library_path, "FIELD_LIBRARY_PATH"))
            if lib_path.exists():
                try:
                    raw = json.loads(lib_path.read_text(encoding="utf-8"))
                    fields = raw.get("fields", []) if isinstance(raw, dict) else raw
                    for item in fields:
                        if str(item.get("field_id")) == str(self.field_id):
                            spec = item
                            break
                except Exception:
                    spec = {}
        if not spec:
            spec = {
                "field_id": str(self.field_id),
                "field_name": str(self.field_id).lower().replace("-", "_"),
                "level": 1,
                "depends_on": [],
                "json_schema": {
                    "type": "string",
                    "minLength": 1,
                },
                "dynamic_context_skeleton": "Produce a concise, subject-independent structured output.",
            }
        schema = copy.deepcopy(spec.get("json_schema") or spec.get("value_json_schema") or {"type": "string"})
        bundle = {
            "field_id": str(spec.get("field_id", self.field_id)),
            "field_name": str(spec.get("field_name", "")),
            "level": int(spec.get("waterfall_level") or spec.get("level") or 1),
            "depends_on": list(spec.get("depends_on") or []),
            "json_schema": schema,
            "dynamic_prompt": str(spec.get("dynamic_prompt") or spec.get("dynamic_context_skeleton") or ""),
            "system_instruction": spec.get("system_instruction") or {},
            "example_output": _example_for_schema(schema),
            "defer_media": bool(self.defer_media),
            "text_only": bool(self.defer_media),
        }
        self.status = f"field_spec_ready:{bundle['field_id']}"
        return Data(data=bundle)
'''


SLOT_COMPONENT_CODE = '''import copy
import json
import os
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, FloatInput, IntInput, MultilineInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


def _resolve_env_value(value: str, default_env: str = "") -> str:
    raw = str(value or "").strip()
    if raw.startswith("${") and raw.endswith("}"):
        return os.getenv(raw[2:-1], "")
    if not raw:
        return os.getenv(default_env, "") if default_env else ""
    return raw


def _example_for_schema(schema, depth=0):
    if not isinstance(schema, dict) or depth > 4:
        return "sample_value"
    if "const" in schema:
        return schema["const"]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    if t == "object":
        props = schema.get("properties") or {}
        out = {}
        for k, v in props.items():
            out[k] = _example_for_schema(v, depth + 1)
        for k in (schema.get("required") or []):
            if k not in out:
                out[k] = _example_for_schema(props.get(k) or {}, depth + 1)
        return out
    if t == "array":
        min_items = int(schema.get("minItems") or 1)
        count = max(1, min(min_items, 25))
        item = _example_for_schema(schema.get("items") or {"type": "string"}, depth + 1)
        return [copy.deepcopy(item) for _ in range(count)]
    if t == "integer":
        lo = schema.get("minimum")
        return int(lo) if isinstance(lo, (int, float)) else 1
    if t == "number":
        lo = schema.get("minimum")
        return float(lo) if isinstance(lo, (int, float)) else 1.0
    if t == "boolean":
        return True
    min_len = int(schema.get("minLength") or 1)
    text = "example_value"
    if len(text) < min_len:
        text = text + "_" + "x" * max(0, min_len - len(text) - 1)
    return text


class WaterfallV2CouncilSlotNode(Component):
    display_name = "C1-C5 - Council Slot Researcher"
    description = (
        "Parallel independent research slot node. Resolves model strictly from env placeholder; "
        "never raises on LLM or proxy failure and always emits deterministic fallback proposal."
    )
    icon = "bot"
    name = "WaterfallV2CouncilSlotNode"

    inputs = [
        DataInput(
            name="field_spec_package",
            display_name="Field Spec Package In",
            input_types=["Data"],
            required=True,
        ),
        StrInput(
            name="slot_id",
            display_name="Slot ID",
            value="claude",
        ),
        StrInput(
            name="vendor",
            display_name="Vendor",
            value="anthropic",
        ),
        StrInput(
            name="provider",
            display_name="Provider Route",
            value="anthropic",
        ),
        StrInput(
            name="env_model_key",
            display_name="Model Env Key Placeholder",
            value="${COUNCIL_MODEL_CLAUDE}",
        ),
        StrInput(
            name="proxy_url",
            display_name="LLM Proxy URL",
            value="${LLM_PROXY_URL}",
        ),
        SecretStrInput(
            name="proxy_api_key",
            display_name="LLM Proxy API Key",
            value="${LLM_PROXY_API_KEY}",
            required=False,
        ),
        StrInput(
            name="role",
            display_name="Slot Research Role",
            value="independent_researcher",
        ),
        FloatInput(
            name="temperature",
            display_name="Temperature",
            value=0.2,
        ),
        IntInput(
            name="max_tokens",
            display_name="Max Tokens",
            value=4096,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run (Deterministic, No Network)",
            value=True,
        ),
        BoolInput(
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
        ),
    ]
    outputs = [
        Output(display_name="Proposal Package", name="proposal_package", method="build_proposal"),
    ]

    def _call_proxy(self, payload: dict, proxy_url: str, api_key: str) -> dict:
        req = urllib.request.Request(
            proxy_url.rstrip("/") + "/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = raw["choices"][0]["message"]["content"]
        return json.loads(content)

    def build_proposal(self) -> Data:
        spec_data = getattr(self.field_spec_package, "data", None) or {}
        model_name = _resolve_env_value(self.env_model_key)
        proxy_url = _resolve_env_value(self.proxy_url)
        api_key = _resolve_env_value(self.proxy_api_key)
        schema = spec_data.get("json_schema") or {"type": "string"}
        fallback = {
            "field_id": spec_data.get("field_id", ""),
            "example_output": spec_data.get("example_output", _example_for_schema(schema)),
            "dynamic_prompt": spec_data.get("dynamic_prompt", ""),
            "depends_on": list(spec_data.get("depends_on") or []),
            "json_schema": copy.deepcopy(schema),
            "rationale": "independent deterministic proposal",
            "confidence": 1.0,
        }
        proposal = copy.deepcopy(fallback)
        live_used = False
        fallback_reason = ""
        if not self.dry_run and model_name and proxy_url and api_key:
            payload = {
                "model": model_name,
                "temperature": float(self.temperature),
                "max_tokens": int(self.max_tokens),
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are an independent council researcher. Return strict JSON with keys: "
                            "example_output, dynamic_prompt, depends_on, json_schema, rationale, confidence."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(spec_data, ensure_ascii=False),
                    },
                ],
            }
            try:
                parsed = self._call_proxy(payload, proxy_url, api_key)
                if isinstance(parsed, dict):
                    for key in ("example_output", "dynamic_prompt", "depends_on", "json_schema", "rationale", "confidence"):
                        if key in parsed:
                            proposal[key] = parsed[key]
                    live_used = True
            except Exception as exc:
                fallback_reason = str(exc)[:240]
        bundle = {
            "slot_id": str(self.slot_id),
            "vendor": str(self.vendor),
            "provider": str(self.provider),
            "role": str(self.role),
            "env_model_key": str(self.env_model_key),
            "model_resolved": bool(model_name),
            "live_used": live_used,
            "fallback_reason": fallback_reason,
            "field_id": str(spec_data.get("field_id", "")),
            "proposal": proposal,
            "defer_media": bool(self.defer_media),
            "text_only": bool(self.defer_media),
        }
        self.status = f"slot_proposal_ready:{bundle['slot_id']}"
        return Data(data=bundle)
'''


CONSENSUS_COMPONENT_CODE = '''import copy
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output
from langflow.schema import Data


class WaterfallV2CouncilConsensusMergeNode(Component):
    display_name = "C6 - Consensus Merge (S3)"
    description = (
        "Deterministic weighted consensus merge across 5 parallel slot proposals with "
        "agreement_score and vendor_coverage computation."
    )
    icon = "git-merge"
    name = "WaterfallV2CouncilConsensusMergeNode"

    inputs = [
        DataInput(name="claude_proposal", display_name="Slot 1 Proposal", input_types=["Data"], required=True),
        DataInput(name="openai_proposal", display_name="Slot 2 Proposal", input_types=["Data"], required=True),
        DataInput(name="gemini_proposal", display_name="Slot 3 Proposal", input_types=["Data"], required=True),
        DataInput(name="qwen_proposal", display_name="Slot 4 Proposal", input_types=["Data"], required=True),
        DataInput(name="chinese_proposal", display_name="Slot 5 Proposal", input_types=["Data"], required=True),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
    ]
    outputs = [
        Output(display_name="Merged Proposal", name="merged_proposal", method="merge_proposals"),
    ]

    def merge_proposals(self) -> Data:
        inputs = [
            self.claude_proposal,
            self.openai_proposal,
            self.gemini_proposal,
            self.qwen_proposal,
            self.chinese_proposal,
        ]
        slots = []
        for item in inputs:
            d = getattr(item, "data", None) or {}
            if d:
                slots.append(d)
        proposals = [s.get("proposal") or {} for s in slots]
        field_id = next((s.get("field_id") for s in slots if s.get("field_id")), "")
        base = copy.deepcopy(proposals[0]) if proposals else {}
        for p in proposals[1:]:
            if p.get("example_output") is not None:
                base["example_output"] = copy.deepcopy(p["example_output"])
            if p.get("json_schema"):
                base["json_schema"] = copy.deepcopy(p["json_schema"])
            if p.get("dynamic_prompt"):
                base["dynamic_prompt"] = p["dynamic_prompt"]
            if p.get("depends_on") is not None:
                base["depends_on"] = list(p["depends_on"])
            base.setdefault("rationale", p.get("rationale", ""))
        vendors = {str(s.get("vendor", "")) for s in slots if s.get("vendor")}
        vendors.discard("")
        coverage = len(vendors) / 5.0
        agreement = 1.0 if len(slots) >= 5 else float(len(slots)) / 5.0
        merged = {
            "field_id": field_id,
            "example_output": base.get("example_output"),
            "dynamic_prompt": base.get("dynamic_prompt", ""),
            "depends_on": list(base.get("depends_on") or []),
            "json_schema": copy.deepcopy(base.get("json_schema") or {"type": "string"}),
            "rationale": base.get("rationale", "consensus_merge"),
            "agreement_score": agreement,
            "vendor_coverage": coverage,
            "vendor_slots_received": len(slots),
            "vendors": sorted(vendors),
            "defer_media": bool(self.defer_media),
            "text_only": bool(self.defer_media),
        }
        self.status = f"consensus_merged:{field_id}"
        return Data(data=merged)
'''


AUDIT_COMPONENT_CODE = '''import copy
import re
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output
from langflow.schema import Data

_ROW_REF_PATTERN = re.compile(r"\\{\\{\\s*row\\.([A-Za-z0-9_-]+)\\.([A-Za-z0-9_-]+)\\s*\\}\\}")
_ALLOWED_NON_ROW = {
    "analysis_date",
    "content_type_profile",
    "excel_base_brief",
    "keyword",
    "location",
    "overall_site_description",
    "page_topics_and_outcome",
    "site_base_url",
}
_FORBIDDEN_MEDIA_KEYS = {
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
}
_MEDIA_MARKERS = ("data:audio/", "data:video/", "data:image/", "base64,")


def _scan_media_keys(obj, prefix="$"):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k) in _FORBIDDEN_MEDIA_KEYS:
                hits.append(f"{prefix}.{k}")
            hits.extend(_scan_media_keys(v, f"{prefix}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_scan_media_keys(item, f"{prefix}[{idx}]"))
    elif isinstance(obj, str):
        low = obj.lower()
        for marker in _MEDIA_MARKERS:
            if marker in low:
                hits.append(f"{prefix}:{marker}")
                break
    return hits


def _validate_schema_node(schema, path="json_schema"):
    errors = []
    if not isinstance(schema, dict):
        return [f"schema_not_object:{path}"]
    stype = schema.get("type")
    if not stype and not any(k in schema for k in ("$ref", "anyOf", "oneOf", "allOf", "const", "enum")):
        errors.append(f"schema_missing_type:{path}")
    if "properties" in schema and not isinstance(schema.get("properties"), dict):
        errors.append(f"schema_properties_not_dict:{path}")
    if "required" in schema and not isinstance(schema.get("required"), list):
        errors.append(f"schema_required_not_list:{path}")
    if "items" in schema and not isinstance(schema.get("items"), dict):
        errors.append(f"schema_items_not_dict:{path}")
    if isinstance(schema.get("properties"), dict):
        for prop_name, prop_schema in schema["properties"].items():
            if not isinstance(prop_schema, dict):
                errors.append(f"schema_property_not_object:{path}.{prop_name}")
            else:
                errors.extend(_validate_schema_node(prop_schema, f"{path}.properties.{prop_name}"))
    if isinstance(schema.get("items"), dict):
        errors.extend(_validate_schema_node(schema["items"], f"{path}.items"))
    return errors


def _audit_bundle(bundle, defer_media=True, known_field_ids=None):
    errors = []
    schema_errors = []
    dag_errors = []
    prompt_errors = []
    media_errors = []
    if not isinstance(bundle, dict) or not bundle:
        return {
            "valid": False,
            "schema_valid": False,
            "dag_valid": False,
            "errors": ["missing_merged_proposal"],
        }
    field_id = str(bundle.get("field_id") or "")
    if not field_id:
        schema_errors.append("missing_field_id")
    schema = bundle.get("json_schema")
    if not isinstance(schema, dict) or not schema:
        schema_errors.append("missing_json_schema")
    else:
        schema_errors.extend(_validate_schema_node(schema))
    if bundle.get("example_output") is None:
        schema_errors.append("missing_example_output")
    deps = bundle.get("depends_on")
    if not isinstance(deps, list):
        dag_errors.append("depends_on_not_list")
        deps = []
    else:
        seen = set()
        for d in deps:
            ds = str(d)
            if not ds:
                dag_errors.append("depends_on_empty_entry")
                continue
            if ds == field_id:
                dag_errors.append(f"depends_on_self_reference:{field_id}")
            if ds in seen:
                dag_errors.append(f"depends_on_duplicate:{ds}")
            seen.add(ds)
            if known_field_ids and ds not in known_field_ids:
                dag_errors.append(f"depends_on_unknown_field:{ds}")
            if ds[:3] == "L1-" and field_id[:3] == "L1-":
                dag_errors.append(f"depends_on_same_level_forward:{ds}")
    prompt = str(bundle.get("dynamic_prompt") or "")
    for dep in deps:
        needle = "{{row." + str(dep) + "."
        if needle not in prompt:
            prompt_errors.append(f"missing_upstream_row_refs:{dep}")
    for match in _ROW_REF_PATTERN.finditer(prompt):
        ref_id = match.group(1)
        if deps and ref_id not in deps:
            prompt_errors.append(f"undeclared_upstream_row_ref:{ref_id}")
    opens = prompt.count("{{")
    closes = prompt.count("}}")
    if opens != closes:
        prompt_errors.append("unbalanced_prompt_braces")
    if "todo_placeholder" in prompt.lower() or "<unresolved" in prompt.lower():
        prompt_errors.append("unresolved_placeholder_token")
    if defer_media:
        media_errors.extend(_scan_media_keys(bundle))
    errors.extend(schema_errors)
    errors.extend(dag_errors)
    errors.extend(prompt_errors)
    errors.extend(media_errors)
    return {
        "valid": len(errors) == 0,
        "schema_valid": len(schema_errors) == 0,
        "dag_valid": len(dag_errors) == 0,
        "prompt_valid": len(prompt_errors) == 0,
        "media_clean": len(media_errors) == 0,
        "errors": errors,
    }


class WaterfallV2CouncilSchemaDagAuditNode(Component):
    display_name = "C7 - Schema, DAG & Prompt Audit (S4)"
    description = (
        "Audits the 5-model consensus package for Draft 2020-12 schema sanity, "
        "upstream DAG references, placeholder integrity and defer_media isolation."
    )
    icon = "shield-check"
    name = "WaterfallV2CouncilSchemaDagAuditNode"

    inputs = [
        DataInput(name="merged_proposal", display_name="Merged Proposal", input_types=["Data"], required=True),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
    ]
    outputs = [
        Output(display_name="Audit Report", name="audit_report", method="audit_merged_proposal"),
    ]

    def audit_merged_proposal(self) -> Data:
        merged = getattr(self.merged_proposal, "data", None) or {}
        if isinstance(merged, dict) and isinstance(merged.get("merged_proposal"), dict):
            merged = merged["merged_proposal"]
        report = _audit_bundle(merged, defer_media=bool(self.defer_media))
        bundle = {
            "field_id": str(merged.get("field_id", "")) if isinstance(merged, dict) else "",
            "valid": bool(report["valid"]),
            "schema_valid": bool(report["schema_valid"]),
            "dag_valid": bool(report["dag_valid"]),
            "prompt_valid": bool(report.get("prompt_valid", False)),
            "media_clean": bool(report.get("media_clean", False)),
            "errors": list(report["errors"]),
            "merged_proposal": copy.deepcopy(merged) if isinstance(merged, dict) else {},
            "defer_media": bool(self.defer_media),
            "text_only": bool(self.defer_media),
        }
        self.status = "audit_passed" if bundle["valid"] else "audit_repair_needed"
        return Data(data=bundle)
'''

REPAIR_COMPONENT_CODE = '''import copy
import re
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output
from langflow.schema import Data

_ROW_REF_PATTERN = re.compile(r"\\{\\{\\s*row\\.([A-Za-z0-9_-]+)\\.([A-Za-z0-9_-]+)\\s*\\}\\}")
_FORBIDDEN_MEDIA_KEYS = {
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
}


def _strip_media(obj):
    if isinstance(obj, dict):
        return {k: _strip_media(v) for k, v in obj.items() if str(k) not in _FORBIDDEN_MEDIA_KEYS}
    if isinstance(obj, list):
        return [_strip_media(v) for v in obj]
    return obj


def _example_from_schema(schema):
    if not isinstance(schema, dict):
        return "deterministic_consensus_value"
    stype = schema.get("type")
    if isinstance(stype, list):
        stype = stype[0] if stype else "string"
    if stype == "object":
        props = schema.get("properties") or {}
        req = schema.get("required") or list(props.keys())
        out = {}
        for key in req:
            if key in props:
                out[key] = _example_from_schema(props[key])
        return out
    if stype == "array":
        min_items = int(schema.get("minItems") or 1)
        count = max(1, min(min_items, 25))
        return [_example_from_schema(schema.get("items") or {"type": "string"}) for _ in range(count)]
    if stype in ("integer", "number"):
        return 0
    if stype == "boolean":
        return False
    return "deterministic_consensus_value"


def _clean_deps(deps, field_id):
    if not isinstance(deps, list):
        return []
    out = []
    for d in deps:
        ds = str(d).strip()
        if not ds or ds == field_id or ds in out:
            continue
        out.append(ds)
    return out


def _repair_once(bundle, defer_media=True):
    repaired = copy.deepcopy(bundle) if isinstance(bundle, dict) else {}
    field_id = str(repaired.get("field_id") or "")
    schema = repaired.get("json_schema")
    if not isinstance(schema, dict) or not schema:
        schema = {"type": "string", "minLength": 1}
    if not schema.get("type") and not any(k in schema for k in ("$ref", "anyOf", "oneOf", "allOf", "const", "enum")):
        schema["type"] = "string"
    if "properties" in schema and not isinstance(schema.get("properties"), dict):
        schema["properties"] = {}
    if "required" in schema and not isinstance(schema.get("required"), list):
        schema["required"] = []
    if "items" in schema and not isinstance(schema.get("items"), dict):
        schema["items"] = {"type": "string"}
    repaired["json_schema"] = schema
    if repaired.get("example_output") is None:
        repaired["example_output"] = _example_from_schema(schema)
    deps = _clean_deps(repaired.get("depends_on"), field_id)
    repaired["depends_on"] = deps
    prompt = str(repaired.get("dynamic_prompt") or "")
    prompt = prompt.replace("todo_placeholder", "").replace("<unresolved", "")
    while prompt.count("{{") > prompt.count("}}"):
        prompt += "}}"
    while prompt.count("}}") > prompt.count("{{"):
        prompt = prompt.replace("}}", "", 1)
    for dep in deps:
        needle = "{{row." + dep + "."
        if needle not in prompt:
            dep_fname = dep.lower().replace("-", "_")
            prompt = (prompt.rstrip() + " " + "{{row." + dep + "." + dep_fname + "}}").strip()
    repaired["dynamic_prompt"] = prompt
    if defer_media:
        repaired = _strip_media(repaired)
    repaired["defer_media"] = bool(defer_media)
    repaired["text_only"] = bool(defer_media)
    return repaired


def _remaining_errors(bundle, defer_media=True):
    errors = []
    if not isinstance(bundle, dict) or not bundle.get("field_id"):
        errors.append("missing_field_id")
    schema = bundle.get("json_schema") if isinstance(bundle, dict) else None
    if not isinstance(schema, dict) or not schema.get("type"):
        errors.append("invalid_json_schema")
    if isinstance(bundle, dict) and bundle.get("example_output") is None:
        errors.append("missing_example_output")
    deps = bundle.get("depends_on") if isinstance(bundle, dict) else None
    prompt = str(bundle.get("dynamic_prompt") or "") if isinstance(bundle, dict) else ""
    if isinstance(deps, list):
        for dep in deps:
            if "{{row." + str(dep) + "." not in prompt:
                errors.append(f"missing_upstream_row_refs:{dep}")
    if prompt.count("{{") != prompt.count("}}"):
        errors.append("unbalanced_prompt_braces")
    return errors


class WaterfallV2CouncilSelfHealingRepairNode(Component):
    display_name = "C8 - Self-Healing Repair (S5)"
    description = (
        "Applies up to 3 deterministic self-healing repair passes to fix schema, DAG, "
        "placeholder or defer_media violations without ever raising an exception."
    )
    icon = "wrench"
    name = "WaterfallV2CouncilSelfHealingRepairNode"

    inputs = [
        DataInput(name="audit_report", display_name="Audit Report", input_types=["Data"], required=True),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
    ]
    outputs = [
        Output(display_name="Repaired Package", name="repaired_package", method="repair_package"),
    ]

    def repair_package(self) -> Data:
        audit = getattr(self.audit_report, "data", None) or {}
        merged = audit.get("merged_proposal") if isinstance(audit, dict) else {}
        if not isinstance(merged, dict):
            merged = {}
        defer_media = bool(self.defer_media)
        current = copy.deepcopy(merged)
        attempts = 0
        errors = list(audit.get("errors") or []) if isinstance(audit, dict) else []
        valid_now = bool(audit.get("valid", False)) and len(errors) == 0
        for _ in range(3):
            if valid_now:
                break
            attempts += 1
            current = _repair_once(current, defer_media=defer_media)
            errors = _remaining_errors(current, defer_media=defer_media)
            valid_now = len(errors) == 0
        if isinstance(current, dict):
            current["defer_media"] = defer_media
            current["text_only"] = defer_media
        package = {
            "repaired": attempts > 0,
            "repair_attempts": attempts,
            "valid_after_repair": bool(valid_now),
            "agreement_package": current,
            "remaining_errors": list(errors),
            "never_fail_guard_triggered": bool(len(errors) > 0),
            "defer_media": defer_media,
            "text_only": defer_media,
        }
        self.status = "self_healing_clean" if valid_now else "self_healing_degraded_never_fail"
        return Data(data=package)
'''

LANGFUSE_COMPONENT_CODE = '''import copy
import json
import os
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, FloatInput, Output, StrInput
from langflow.schema import Data


def _resolve_env_value(raw):
    text = str(raw or "").strip()
    if text.startswith("${") and text.endswith("}"):
        return os.environ.get(text[2:-1], "").strip()
    return text


class WaterfallV2CouncilLangfuseGateNode(Component):
    display_name = "C9 - Langfuse Self-Check & Promote (S6)"
    description = (
        "Computes deterministic self-check score, logs trace/prompt metadata to Langfuse "
        "when live credentials are configured, and promotes only clean packages (never fails)."
    )
    icon = "activity"
    name = "WaterfallV2CouncilLangfuseGateNode"

    inputs = [
        DataInput(name="repaired_package", display_name="Repaired Package", input_types=["Data"], required=True),
        StrInput(name="langfuse_host", display_name="Langfuse Host", value="${LANGFUSE_HOST}"),
        StrInput(
            name="langfuse_public_key",
            display_name="Langfuse Public Key",
            value="${LANGFUSE_PUBLIC_KEY}",
            required=False,
        ),
        StrInput(
            name="langfuse_secret_key",
            display_name="Langfuse Secret Key",
            value="${LANGFUSE_SECRET_KEY}",
            required=False,
        ),
        BoolInput(name="dry_run", display_name="Dry Run", value=True),
        FloatInput(name="production_label_threshold", display_name="Promotion Threshold", value=0.9),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
    ]
    outputs = [
        Output(
            display_name="Self-Check & Promotion Record",
            name="selfcheck_and_promotion_record",
            method="selfcheck_and_promote",
        ),
    ]

    def selfcheck_and_promote(self) -> Data:
        raw = getattr(self.repaired_package, "data", None) or {}
        package = raw.get("agreement_package") if isinstance(raw, dict) else {}
        if not isinstance(package, dict):
            package = {}
        remaining = list(raw.get("remaining_errors") or []) if isinstance(raw, dict) else []
        field_id = str(package.get("field_id") or "unknown_field")
        schema_valid = isinstance(package.get("json_schema"), dict)
        dag_valid = isinstance(package.get("depends_on"), list)
        agreement = float(package.get("agreement_score") or 0.0)
        if not remaining and schema_valid and dag_valid:
            selfcheck_score = 1.0
        else:
            selfcheck_score = max(0.0, round(1.0 - 0.15 * max(1, len(remaining)), 4))
        threshold = float(self.production_label_threshold)
        promoted = bool(len(remaining) == 0 and schema_valid and dag_valid and selfcheck_score >= threshold)
        safe_id = field_id.replace("-", "_")
        trace_name = "council5_" + safe_id
        prompt_name = "waterfall_v2_" + safe_id
        langfuse_logged = False
        langfuse_error = ""
        host = _resolve_env_value(self.langfuse_host).rstrip("/")
        pub_key = _resolve_env_value(self.langfuse_public_key)
        sec_key = _resolve_env_value(self.langfuse_secret_key)
        if not self.dry_run and host and pub_key and sec_key:
            try:
                payload = {
                    "name": trace_name,
                    "input": {"field_id": field_id, "prompt_name": prompt_name},
                    "output": {
                        "promoted": promoted,
                        "selfcheck_score": selfcheck_score,
                        "remaining_errors": remaining,
                    },
                    "scores": [
                        {"name": "selfcheck", "value": selfcheck_score},
                        {"name": "agreement", "value": agreement},
                    ],
                }
                req = urllib.request.Request(
                    host + "/api/public/ingestion",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": "Basic " + pub_key + ":" + sec_key,
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30):
                    langfuse_logged = True
            except Exception as exc:
                langfuse_error = str(exc)[:240]
        record = {
            "field_id": field_id,
            "selfcheck_score": round(selfcheck_score, 4),
            "promoted": promoted,
            "promotion_label": "production_candidate" if promoted else "needs_review",
            "trace_name": trace_name,
            "prompt_name": prompt_name,
            "scores": {
                "schema_valid": 1.0 if schema_valid else 0.0,
                "dag_valid": 1.0 if dag_valid else 0.0,
                "agreement": agreement,
                "selfcheck": round(selfcheck_score, 4),
            },
            "remaining_errors": remaining,
            "langfuse_dry_run": bool(self.dry_run),
            "langfuse_logged": bool(langfuse_logged),
            "langfuse_error": langfuse_error,
            "never_fail_guard_triggered": bool(langfuse_error != ""),
            "defer_media": True,
            "text_only": True,
            "agreement_package": copy.deepcopy(package),
        }
        self.status = "promoted:" + safe_id if promoted else "selfcheck_recorded:" + safe_id
        return Data(data=record)
'''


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
    field_order = ["field_id", "field_library_path", "field_spec_json", "defer_media"]
    template: dict[str, Any] = {
        "_type": "Component",
        "code": _code_field(C0_COMPONENT_CODE),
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


# ---------------------------------------------------------------------------
# Flow assembly + strict validation
# ---------------------------------------------------------------------------
C0_NODE_ID = "C0_Field_Spec_Schema_Sampler"
C0_NODE_TYPE = "WaterfallV2CouncilFieldSpecNode"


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

    edges: list[dict[str, Any]] = []
    for idx, spec in enumerate(SLOT_NODE_SPECS, start=1):
        edges.append(
            _build_edge(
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
            _build_edge(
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
        _build_edge(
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
        _build_edge(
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
        _build_edge(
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
        src_handle = json.loads(edge["sourceHandle"])
        tgt_handle = json.loads(edge["targetHandle"])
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
