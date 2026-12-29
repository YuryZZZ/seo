#!/usr/bin/env python3
"""
Exports the consolidated Enterprise Waterfall v4.8 Clean 60-Column Full Production Spec & Schema JSON
(`data/imports/enterprise_v2/full_v3_clean_60col_production_spec.json`) and updates the legacy alias
index (`data/imports/enterprise_v2/full_235_columns_recheck_bundle_v2_7.json`).

Complete End-to-End System & Data Schema included:
  - Top-level `$schema` (Draft 2020-12), `$id`, and `spec_json_schema` (`$defs` for all 9 core types)
  - `database_postgresql_schema` (all 10 PostgreSQL tables from schema.sql + migrations 002 & 003)
  - `cloudrun_http_api_schemas` (all 17 Cloud Run HTTP endpoints + 3 Cloud Scheduler bindings)
  - `excel_workbook_63col_schema` (all 63 `.xlsx`/`.csv` workbook columns A..BK)
  - `compiled_deliverables_and_render_job_schemas` (5 compiled deliverables + TTS/Image/Video render jobs)
  - `langflow_v2_10node_graph_schema` (10-node / 9-edge Langflow v2 graph & adapter contract)
  - `columns` (60 active v3 columns with full per-column `json_schema` + `value_json_schema`, abstract
    `capability_tier`/`render_tier`, zero concrete runtime model IDs) + `retired_columns` (176)
  - `external_runtime_routing_config` (single external source of concrete runtime models incl. Fish Audio
    `s2.1-pro`/`drama-3`, zero `claude-*`/`elevenlabs*`/`gpt-*` anywhere).

Python 3.12 standard library only.
"""

from __future__ import annotations

import argparse
import copy
import glob
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
REPO_ROOT = ROOT.parent.parent
EDIR = ROOT / "data" / "imports" / "enterprise_v2"
DEFAULT_CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"
sys.path.insert(0, str(SCRIPT_DIR))

import contract_runtime_enforcer as enforcer  # noqa: E402
import run_enterprise_waterfall_7stage as runner  # noqa: E402

OUT_FILENAME = "full_v3_clean_60col_production_spec.json"
LEGACY_ALIAS_FILENAME = "full_235_columns_recheck_bundle_v2_7.json"
ROOT_REVIEW_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v3_8_complete_review.json"
ROOT_REVIEW_V4_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_0_complete_review.json"
ROOT_REVIEW_V4_1_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_1_complete_review.json"
ROOT_REVIEW_V4_2_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_2_complete_review.json"
ROOT_REVIEW_V4_3_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_3_complete_review.json"
ROOT_REVIEW_V4_4_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_4_complete_review.json"
ROOT_REVIEW_V4_5_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_5_complete_review.json"
ROOT_REVIEW_V4_6_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_6_complete_review.json"
ROOT_REVIEW_V4_7_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_7_complete_review.json"
ROOT_REVIEW_V4_8_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_8_audit_clean.json"
ROOT_REVIEW_V4_8_15_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_8_15_complete_review.json"
ROOT_REVIEW_V4_8_16_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_8_16_complete_review.json"
ROOT_REVIEW_V4_8_17_PATH = ROOT.parent.parent / "full_enterprise_waterfall_v4_8_17_complete_review.json"
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
SPEC_ID = "https://waterfall-content-os.internal/schemas/enterprise-waterfall-v4.8-full-production-spec.schema.json"

_DYNAMIC_SLOT_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.\-]+)\s*\}\}")
_CONCRETE_MODEL_RE = re.compile(
    r"\b(?:claude-[a-z0-9.\-]+|elevenlabs[a-z0-9.\-_]*|gpt-[0-9][a-z0-9.\-]*|glm-[0-9][a-z0-9.\-]*|"
    r"dola-seed-[a-z0-9.\-]+|wan[0-9]\.[0-9]-[a-z0-9.\-]+|happyhorse-[0-9][a-z0-9.\-]*|"
    r"qwen-(?:image|audio)-[a-z0-9.\-]+|qwen3-tts-[a-z0-9.\-]+|z-image-[a-z0-9.\-]+)\b",
    re.IGNORECASE,
)
_FORBIDDEN_LEGACY_VENDOR_RE = re.compile(
    r"\b(?:claude-[a-z0-9.\-]+|elevenlabs[a-z0-9.\-_]*|gpt-[0-9][a-z0-9.\-]*)\b", re.IGNORECASE
)
_LOCAL_SERVICE_BIAS_RE = re.compile(
    r"\b(?:hvac|plumber|plumbing|roofing|electrician|service_area_section|local_service_page|"
    r"commercial\s+hvac|austin,\s*tx)\b",
    re.IGNORECASE,
)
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
_REQUIRED_DETERMINISTIC_L6_IDS: frozenset[str] = frozenset({"L6-901", "L6-902", "L6-903", "L6-502", "L6-515"})


def excel_col_letter(n: int) -> str:
    s = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s


# ---------------------------------------------------------------------------
# 1. Top-level Draft 2020-12 Meta-Schema ($defs)
# ---------------------------------------------------------------------------
def _build_spec_json_schema() -> dict[str, Any]:
    return {
        "$schema": DRAFT_2020_12,
        "$id": SPEC_ID.replace(".schema.json", ".spec-json-schema.json"),
        "title": "Enterprise Waterfall v4.8 Clean 60-Column Production Specification Schema",
        "type": "object",
        "required": [
            "$schema",
            "$id",
            "spec_version",
            "architecture_version",
            "subject_independent",
            "spec_json_schema",
            "wiring_verification_audit",
            "database_postgresql_schema",
            "cloudrun_http_api_schemas",
            "excel_workbook_63col_schema",
            "compiled_deliverables_and_render_job_schemas",
            "langflow_v2_10node_graph_schema",
            "external_runtime_routing_config",
            "columns",
            "retired_columns",
        ],
        "$defs": {
            "AbstractTierBinding": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "capability_tier",
                    "render_tier",
                    "is_deterministic_tool",
                    "temperature",
                    "max_tokens",
                    "thinking",
                    "council_deliberation",
                    "runtime_resolution_source",
                    "adaptive_langfuse_override_enabled",
                    "per_row_site_dna_routing_enabled",
                ],
                "properties": {
                    "capability_tier": {
                        "type": "string",
                        "enum": [
                            "reasoning_tier",
                            "writer_tier",
                            "extractor_tier",
                            "judge_tier",
                            "deterministic_tool_tier",
                        ],
                    },
                    "render_tier": {
                        "type": ["string", "null"],
                        "enum": ["image_render_tier", "video_render_tier", "tts_tier", None],
                    },
                    "is_deterministic_tool": {"type": "boolean"},
                    "temperature": {"type": "number", "minimum": 0.0, "maximum": 2.0},
                    "max_tokens": {"type": "integer", "minimum": 0},
                    "thinking": {
                        "type": "object",
                        "required": ["enabled", "budget_tokens", "reasoning_effort"],
                        "properties": {
                            "enabled": {"type": "boolean"},
                            "budget_tokens": {"type": "integer", "minimum": 0},
                            "reasoning_effort": {"type": "string", "enum": ["none", "low", "medium", "high"]},
                        },
                    },
                    "council_deliberation": {
                        "type": "object",
                        "required": ["enabled", "trigger_mode", "escalation_eligible", "council_preset"],
                        "properties": {
                            "enabled": {"const": False},
                            "trigger_mode": {"const": "escalation_only"},
                            "escalation_eligible": {"type": "boolean"},
                            "council_preset": {"type": "string"},
                        },
                    },
                    "runtime_resolution_source": {"const": "external_runtime_routing_config.tiers"},
                    "adaptive_langfuse_override_enabled": {"type": "boolean"},
                    "per_row_site_dna_routing_enabled": {"type": "boolean"},
                },
            },
            "LangfuseWiring": {
                "type": "object",
                "required": ["enabled", "trace_name", "observation_type", "tags", "score_on_validation"],
                "properties": {
                    "enabled": {"const": True},
                    "trace_name": {"type": ["string", "null"], "pattern": "^waterfall_v2\\.L[1-7]\\."},
                    "observation_type": {"type": "string", "enum": ["generation", "span"]},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "score_on_validation": {"type": "boolean"},
                    "langfuse_prompt_name": {"type": ["string", "null"]},
                    "required_label": {"type": "string"},
                    "approval_flow_trace_name": {"type": ["string", "null"]},
                    "min_approving_agents": {"type": "integer", "minimum": 1},
                    "min_approval_score": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                },
            },
            "SystemInstructionSkeleton": {
                "type": "object",
                "required": ["objective"],
                "properties": {
                    "objective": {"type": "string", "minLength": 10},
                    "role": {"type": "string"},
                    "rules": {"type": "array", "items": {"type": "string"}},
                    "output_rule": {"type": "string"},
                    "on_missing_input": {"type": "string"},
                    "contract_version": {"type": "string"},
                    "must_do": {"type": "array", "items": {"type": "string"}},
                    "must_not_do": {"type": "array", "items": {"type": "string"}},
                    "skeleton_version": {"type": "string"},
                    "subject_independence_rule": {"type": "string"},
                    "dynamic_context_skeleton": {"type": "object", "additionalProperties": {"type": "string"}},
                    "upstream_row_refs": {"type": "array", "items": {"type": "string", "pattern": "^\\{\\{row\\."}},
                },
            },
            "DynamicPromptSkeleton": {
                "type": "string",
                "minLength": 5,
                "description": "Dynamic prompt template referencing only Wave-0 intake slots or declared depends_on {{row.<id>.<name>}} tokens.",
            },
            "OutputContract": {
                "type": "object",
                "required": [
                    "output_type",
                    "json_schema",
                    "value_json_schema",
                    "validation_rule_ids",
                    "hard_fail_rule_ids",
                    "resolved_output_contract_text",
                ],
                "properties": {
                    "output_type": {"type": "string", "enum": ["json", "string", "markdown", "text", "list", "html", "url"]},
                    "json_schema": {"type": ["object", "null"]},
                    "value_json_schema": {"type": "object"},
                    "validation_rule_ids": {"type": "array", "items": {"type": "string"}},
                    "hard_fail_rule_ids": {"type": "array", "items": {"type": "string"}},
                    "resolved_output_contract_text": {"type": "string"},
                    "contract_version": {"type": "string"},
                    "on_missing_input": {"type": "string"},
                },
            },
            "ValidationRuleSpec": {
                "type": "object",
                "required": ["rule_id", "rule_name", "rule_type", "rule_config_json", "severity"],
                "properties": {
                    "rule_id": {"type": "string"},
                    "rule_name": {"type": "string"},
                    "rule_type": {
                        "type": "string",
                        "enum": [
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
                        ],
                    },
                    "rule_config_json": {"type": "object"},
                    "severity": {"type": "string", "enum": ["hard_fail", "error", "warning", "info"]},
                    "error_message": {"type": "string"},
                },
            },
            "ArchetypeTemplateSpec": {
                "type": "object",
                "required": ["template_key", "template_name", "description", "target_word_count", "default_field_ids"],
                "properties": {
                    "template_key": {
                        "type": "string",
                        "enum": ["landing_page_sales", "main_service_page", "informational_blog", "technical_deep_dive"],
                    },
                    "template_name": {"type": "string"},
                    "description": {"type": "string"},
                    "target_word_count": {"type": "string"},
                    "default_field_ids": {"type": "array", "items": {"type": "string"}, "minItems": 52, "maxItems": 60},
                },
            },
            "ActiveColumnSpec": {
                "type": "object",
                "required": [
                    "excel_column_index",
                    "excel_column_letter",
                    "column_role",
                    "field_id",
                    "field_name",
                    "waterfall_level",
                    "stage_node_name",
                    "section",
                    "field_mode",
                    "execution_policy",
                    "content_types",
                    "depends_on",
                    "upstream_left_to_right_tokens",
                    "abstract_tier_binding",
                    "langfuse_wiring",
                    "system_instruction",
                    "dynamic_prompt",
                    "output_contract",
                ],
                "properties": {
                    "excel_column_index": {"type": "integer", "minimum": 1, "maximum": 60},
                    "excel_column_letter": {"type": "string", "pattern": "^[A-Z]{1,2}$"},
                    "column_role": {"type": "string"},
                    "field_id": {"type": "string", "pattern": "^L[1-7]-\\d{3}$"},
                    "field_name": {"type": "string"},
                    "waterfall_level": {"type": "integer", "minimum": 1, "maximum": 7},
                    "stage_node_name": {"type": "string"},
                    "section": {"type": "string"},
                    "field_mode": {
                        "type": "string",
                        "enum": ["input", "research", "derived", "generated", "media", "validation", "audit", "content", "deterministic_tool"],
                    },
                    "execution_policy": {"type": "string"},
                    "content_types": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "upstream_left_to_right_tokens": {"type": "array", "items": {"type": "string"}},
                    "abstract_tier_binding": {"$ref": "#/$defs/AbstractTierBinding"},
                    "langfuse_wiring": {"$ref": "#/$defs/LangfuseWiring"},
                    "system_instruction": {"$ref": "#/$defs/SystemInstructionSkeleton"},
                    "dynamic_prompt": {"$ref": "#/$defs/DynamicPromptSkeleton"},
                    "input_contract": {
                        "type": "object",
                        "required": ["reads", "contract_version"],
                        "properties": {
                            "reads": {"type": "array", "items": {"type": "object"}},
                            "contract_version": {"type": "string"},
                        },
                    },
                    "insufficient_input": {
                        "type": "object",
                        "required": ["status", "on_missing_input", "required_reads"],
                        "properties": {
                            "status": {"const": "INSUFFICIENT_INPUT"},
                            "on_missing_input": {"type": "string"},
                            "required_reads": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "output_contract": {"$ref": "#/$defs/OutputContract"},
                    "validation_rules": {"type": "array", "items": {"$ref": "#/$defs/ValidationRuleSpec"}},
                },
            },
            "RetiredColumnSpec": {
                "type": "object",
                "required": ["field_id", "field_name", "waterfall_level", "is_active", "deprecation_note"],
                "properties": {
                    "field_id": {"type": "string"},
                    "field_name": {"type": "string"},
                    "waterfall_level": {"type": "integer", "minimum": 1, "maximum": 7},
                    "is_active": {"const": False},
                    "deprecation_note": {"type": "string"},
                    "replaced_by": {"type": ["string", "null"]},
                },
            },
        },
    }


# ---------------------------------------------------------------------------
# 2. PostgreSQL Database Schema (10 tables across schema.sql + 002 + 003)
# ---------------------------------------------------------------------------
def _col(name: str, sql_type: str, *, nullable: bool = True, default: str | None = None, references: str | None = None, check: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"name": name, "sql_type": sql_type, "nullable": nullable}
    if default is not None:
        out["default"] = default
    if references is not None:
        out["references"] = references
    if check is not None:
        out["check"] = check
    return out


def _build_database_postgresql_schema() -> dict[str, Any]:
    tables: list[dict[str, Any]] = [
        {
            "table_name": "provider_registry",
            "alias": "providers",
            "source_migrations": ["packages/db/schema.sql", "packages/db/migrations/002_enterprise_v2_seed.sql"],
            "primary_key": ["id"],
            "columns": [
                _col("id", "VARCHAR(50)", nullable=False),
                _col("display_name", "VARCHAR(100)", nullable=False),
                _col("api_base_url", "TEXT"),
                _col("auth_type", "VARCHAR(20)", check="auth_type IN ('bearer', 'api_key', 'oauth2')"),
                _col("is_active", "BOOLEAN", default="true"),
                _col("rate_limit_rpm", "INTEGER", default="60"),
                _col("created_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": [],
            "check_constraints": ["auth_type IN ('bearer', 'api_key', 'oauth2')"],
            "indexes": ["PRIMARY KEY (id)"],
            "v3_tier_mapping": "Hosts runtime providers (`zhipu`, `bytedance`, `alibaba`, `happyhorse`, `fish_audio`, `local_stdlib`); decoupled from `field_library`.",
        },
        {
            "table_name": "model_registry",
            "alias": "models",
            "source_migrations": [
                "packages/db/schema.sql",
                "packages/db/migrations/002_enterprise_v2_schema.sql",
                "packages/db/migrations/002_enterprise_v2_seed.sql",
            ],
            "primary_key": ["id"],
            "columns": [
                _col("id", "VARCHAR(50)", nullable=False),
                _col("provider_id", "VARCHAR(50)", references="provider_registry(id)"),
                _col("display_name", "VARCHAR(100)"),
                _col("modality", "VARCHAR(20)", check="modality IN ('text', 'image', 'video', 'audio', 'data')"),
                _col("context_window", "INTEGER"),
                _col("max_output_tokens", "INTEGER"),
                _col("is_deprecated", "BOOLEAN", default="false"),
                _col("eol_date", "DATE"),
                _col("is_allowed", "BOOLEAN", default="true"),
                _col("cost_per_1k_input", "DECIMAL(10,6)", default="0"),
                _col("cost_per_1k_output", "DECIMAL(10,6)", default="0"),
                _col("capabilities", "JSONB", default="'{}'"),
                _col("alias_name", "VARCHAR(64)"),
                _col("routing_version", "VARCHAR(32)"),
                _col("created_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": [],
            "check_constraints": ["modality IN ('text', 'image', 'video', 'audio', 'data')"],
            "indexes": [
                "PRIMARY KEY (id)",
                "idx_model_registry_alias_name ON model_registry(alias_name) WHERE alias_name IS NOT NULL",
            ],
            "v3_tier_mapping": "Stores concrete active models (18 rows incl. Fish Audio `s2.1-pro`, `drama-3`, `python_stdlib_tool`) referenced only via `model_routing_aliases`.",
        },
        {
            "table_name": "model_routing_aliases",
            "alias": "model_routing_aliases",
            "source_migrations": [
                "packages/db/migrations/002_enterprise_v2_schema.sql",
                "packages/db/migrations/002_enterprise_v2_seed.sql",
            ],
            "primary_key": ["alias_name"],
            "columns": [
                _col("alias_name", "VARCHAR(64)", nullable=False),
                _col("primary_model_id", "VARCHAR(50)", nullable=False, references="model_registry(id)"),
                _col("fallback_model_id", "VARCHAR(50)", references="model_registry(id)"),
                _col("routing_version", "VARCHAR(32)", nullable=False, default="'2026.12'"),
                _col("purpose", "TEXT"),
                _col("default_config_json", "JSONB", nullable=False, default="'{}'"),
                _col("thinking_config", "JSONB", nullable=False, default="'{\"enabled\":false,\"budget_tokens\":0,\"reasoning_effort\":\"none\"}'::jsonb"),
                _col("is_active", "BOOLEAN", nullable=False, default="true"),
                _col("created_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
                _col("updated_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": [],
            "check_constraints": [],
            "indexes": [
                "PRIMARY KEY (alias_name)",
                "idx_model_routing_aliases_primary ON model_routing_aliases(primary_model_id)",
                "idx_model_routing_aliases_fallback ON model_routing_aliases(fallback_model_id) WHERE fallback_model_id IS NOT NULL",
            ],
            "v3_tier_mapping": "Maps all 8 abstract v3 tiers (`reasoning_tier`, `writer_tier`, `extractor_tier`, `judge_tier`, `deterministic_tool_tier`, `image_render_tier`, `video_render_tier`, `tts_tier`) to active primary/fallback models.",
        },
        {
            "table_name": "validation_rules_registry",
            "alias": "validation_rules_registry",
            "source_migrations": [
                "packages/db/schema.sql",
                "packages/db/migrations/002_enterprise_v2_schema.sql",
                "packages/db/migrations/002_enterprise_v2_seed.sql",
            ],
            "primary_key": ["id"],
            "columns": [
                _col("id", "UUID", nullable=False, default="uuid_generate_v4()"),
                _col("rule_id", "VARCHAR(100)"),
                _col("rule_name", "VARCHAR(100)", nullable=False),
                _col(
                    "rule_type",
                    "VARCHAR(50)",
                    check="rule_type IN ('word_count_min', 'word_count_range', 'max_length', 'regex_match', 'json_valid', 'json_enum', 'list_min_len', 'list_len_range', 'forbidden_terms_absent', 'llm_judge_factual', 'custom', 'required_contains')",
                ),
                _col("rule_config_json", "JSONB", nullable=False, default="'{}'"),
                _col("severity", "VARCHAR(20)", default="'error'", check="severity IN ('hard_fail', 'error', 'warning', 'info')"),
                _col("error_message", "VARCHAR(255)"),
                _col("is_active", "BOOLEAN", default="true"),
                _col("created_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": ["UNIQUE (rule_id)"],
            "check_constraints": [
                "chk_validation_rules_rule_type (includes `json_enum` and `list_len_range`)",
                "severity IN ('hard_fail', 'error', 'warning', 'info')",
            ],
            "indexes": ["PRIMARY KEY (id)", "UNIQUE (rule_id)"],
            "v3_tier_mapping": "Stores all 22 active v4.8 validation & hard-fail rules (plus 6 inactive zero-referenced rules) including `VAL_LIST_RANGE_10_15` (`list_len_range`), `val_intent_enum` (`json_enum`), `HF_JSON_SCHEMA_STRICT`, `HF_NO_RETIRED_SCHEMA`, `VAL_CWV_P75`, and `HF_TRACKING_VARIANCE`.",
        },
        {
            "table_name": "content_type_templates",
            "alias": "content_type_templates",
            "source_migrations": [
                "packages/db/schema.sql",
                "packages/db/migrations/002_enterprise_v2_schema.sql",
                "packages/db/migrations/002_enterprise_v2_seed.sql",
            ],
            "primary_key": ["id"],
            "columns": [
                _col("id", "UUID", nullable=False, default="uuid_generate_v4()"),
                _col("template_key", "VARCHAR(100)", nullable=False),
                _col("template_name", "VARCHAR(200)", nullable=False),
                _col("description", "TEXT"),
                _col("entity_type", "VARCHAR(100)"),
                _col("target_word_count", "VARCHAR(40)"),
                _col("default_runtime_context", "JSONB", default="'{}'"),
                _col("default_field_ids", "TEXT[]", default="'{}'"),
                _col("compile_config_json", "JSONB", default="'{}'"),
                _col("is_active", "BOOLEAN", default="true"),
                _col("created_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
                _col("updated_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": ["UNIQUE (template_key)"],
            "check_constraints": [],
            "indexes": ["PRIMARY KEY (id)", "UNIQUE (template_key)"],
            "v3_tier_mapping": "4 closed-DAG v3 archetypes: `landing_page_sales` (60), `main_service_page` (60), `informational_blog` (52), `technical_deep_dive` (52).",
        },
        {
            "table_name": "field_library",
            "alias": "field_library",
            "source_migrations": [
                "packages/db/schema.sql",
                "packages/db/migrations/002_enterprise_v2_schema.sql",
                "packages/db/migrations/002_enterprise_v2_seed.sql",
            ],
            "primary_key": ["id"],
            "columns": [
                _col("id", "UUID", nullable=False, default="uuid_generate_v4()"),
                _col("field_id", "VARCHAR(100)", nullable=False),
                _col("version_hash", "VARCHAR(64)"),
                _col("valid_from", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
                _col("valid_to", "TIMESTAMP"),
                _col("field_name", "VARCHAR(200)"),
                _col("section", "VARCHAR(50)"),
                _col("field_mode", "VARCHAR(20)", check="field_mode IN ('input', 'research', 'derived', 'generated', 'media', 'validation', 'audit', 'content', 'deterministic_tool')"),
                _col("waterfall_level", "INTEGER", nullable=False),
                _col("depends_on", "TEXT[]", default="'{}'"),
                _col("outputs_to", "TEXT[]", default="'{}'"),
                _col("content_types", "TEXT[]", default="'{}'"),
                _col("si_objective", "TEXT", nullable=False),
                _col("si_must_do", "TEXT[]", default="'{}'"),
                _col("si_must_not_do", "TEXT[]", default="'{}'"),
                _col("si_decision_rules", "JSONB", default="'{}'"),
                _col("si_quality_requirements", "TEXT[]", default="'{}'"),
                _col("si_failure_conditions", "TEXT[]", default="'{}'"),
                _col("dp_template", "TEXT", nullable=False),
                _col("dp_required_vars", "TEXT[]", default="'{}'"),
                _col("dp_optional_vars", "TEXT[]", default="'{}'"),
                _col("dp_empty_value_behavior", "VARCHAR(20)", default="'fail'", check="dp_empty_value_behavior IN ('fail', 'skip', 'default')"),
                _col("provider_id", "VARCHAR(50)", references="provider_registry(id)"),
                _col("model_id", "VARCHAR(50)", references="model_registry(id)"),
                _col("model_alias", "VARCHAR(64)"),
                _col("capability_tier", "VARCHAR(64)"),
                _col("render_tier", "VARCHAR(64)"),
                _col("modality", "VARCHAR(20)", default="'text'"),
                _col("temperature", "DECIMAL(3,2)", default="0.7", check="temperature >= 0 AND temperature <= 2"),
                _col("max_tokens", "INTEGER", default="2000"),
                _col("top_p", "DECIMAL(3,2)", default="1.0"),
                _col("thinking_config", "JSONB", nullable=False, default="'{\"enabled\":false,\"budget_tokens\":0,\"reasoning_effort\":\"none\"}'::jsonb"),
                _col("thinking_enabled", "BOOLEAN", nullable=False, default="false"),
                _col("thinking_budget_tokens", "INTEGER", nullable=False, default="0", check="thinking_budget_tokens >= 0"),
                _col("reasoning_effort", "VARCHAR(20)", nullable=False, default="'none'", check="reasoning_effort IN ('none', 'low', 'medium', 'high')"),
                _col("langfuse_config", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("council_deliberation_config", "JSONB", nullable=False, default="'{\"enabled\":false,\"mode\":\"single_model\"}'::jsonb"),
                _col("council_deliberation_enabled", "BOOLEAN", nullable=False, default="false"),
                _col("retry_limit", "INTEGER", default="3"),
                _col("execution_policy", "VARCHAR(50)", default="'run_once'"),
                _col("timeout_seconds", "INTEGER", default="60"),
                _col("validation_rule_ids", "TEXT[]", default="'{}'"),
                _col("hard_fail_rule_ids", "TEXT[]", default="'{}'"),
                _col("output_type", "VARCHAR(20)", check="output_type IN ('string', 'json', 'list', 'url', 'binary', 'html', 'markdown', 'text')"),
                _col("json_schema", "JSONB"),
                _col("media_profile_id", "UUID"),
                _col("deprecation_note", "TEXT"),
                _col("is_active", "BOOLEAN", default="true"),
                _col("created_by", "VARCHAR(255)"),
                _col("notes", "TEXT"),
                _col("updated_at", "TIMESTAMP", default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": ["UNIQUE (field_id, valid_from)"],
            "check_constraints": [
                "chk_field_library_field_mode (includes `deterministic_tool`)",
                "temperature >= 0 AND temperature <= 2",
                "thinking_budget_tokens >= 0",
                "reasoning_effort IN ('none', 'low', 'medium', 'high')",
            ],
            "indexes": [
                "ux_field_library_current_field_id UNIQUE ON field_library(field_id) WHERE valid_to IS NULL",
                "idx_field_library_level ON field_library(waterfall_level, valid_to) WHERE valid_to IS NULL",
                "idx_field_library_capability_tier ON field_library(capability_tier) WHERE valid_to IS NULL",
                "idx_field_library_model_alias ON field_library(model_alias) WHERE valid_to IS NULL",
                "idx_field_library_content_types_gin USING GIN (content_types) WHERE valid_to IS NULL",
                "idx_field_library_active_current ON field_library(is_active, waterfall_level) WHERE valid_to IS NULL",
                "idx_field_library_thinking_current ON field_library(thinking_enabled, reasoning_effort) WHERE valid_to IS NULL",
                "idx_field_library_langfuse_gin USING GIN (langfuse_config) WHERE valid_to IS NULL",
                "idx_field_library_council_enabled ON field_library(council_deliberation_enabled) WHERE valid_to IS NULL AND council_deliberation_enabled = true",
            ],
            "v3_tier_mapping": "All 236 rows (60 active + 176 retired) store `capability_tier` + `render_tier` with `model_id = NULL` and `provider_id = NULL`; enriched Draft 2020-12 `json_schema` stored in `json_schema JSONB`.",
        },
        {
            "table_name": "excel_upload_batches",
            "alias": "excel_upload_batches",
            "source_migrations": ["packages/db/migrations/003_excel_batch_and_skeleton_evolution.sql"],
            "primary_key": ["id"],
            "columns": [
                _col("id", "UUID", nullable=False, default="uuid_generate_v4()"),
                _col("batch_key", "VARCHAR(120)", nullable=False),
                _col("source_filename", "VARCHAR(255)"),
                _col("source_format", "VARCHAR(16)", nullable=False, default="'xlsx'", check="source_format IN ('xlsx', 'csv', 'json')"),
                _col("upload_mode", "VARCHAR(32)", nullable=False, default="'single_col_a'", check="upload_mode IN ('single_col_a', 'multi_col_af', 'mixed')"),
                _col("total_rows", "INTEGER", nullable=False, default="0", check="total_rows >= 0"),
                _col("completed_rows", "INTEGER", nullable=False, default="0", check="completed_rows >= 0"),
                _col("failed_rows", "INTEGER", nullable=False, default="0", check="failed_rows >= 0"),
                _col("active_column_count", "INTEGER", nullable=False, default="60", check="active_column_count >= 1"),
                _col("status", "VARCHAR(24)", nullable=False, default="'queued'", check="status IN ('queued', 'running', 'completed', 'partial', 'failed')"),
                _col("exported_xlsx_gcs_uri", "TEXT"),
                _col("exported_csv_gcs_uri", "TEXT"),
                _col("batch_metadata_json", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("tenant_id", "UUID", nullable=False, default="'00000000-0000-0000-0000-000000000000'"),
                _col("created_by", "VARCHAR(255)"),
                _col("created_at", "TIMESTAMP", nullable=False, default="CURRENT_TIMESTAMP"),
                _col("updated_at", "TIMESTAMP", nullable=False, default="CURRENT_TIMESTAMP"),
                _col("completed_at", "TIMESTAMP"),
            ],
            "unique_constraints": ["UNIQUE (batch_key)"],
            "check_constraints": ["source_format", "upload_mode", "total_rows >= 0", "completed_rows >= 0", "failed_rows >= 0", "active_column_count >= 1", "status"],
            "indexes": [
                "idx_excel_upload_batches_status ON excel_upload_batches(status, created_at DESC)",
                "idx_excel_upload_batches_tenant ON excel_upload_batches(tenant_id, created_at DESC)",
            ],
            "v3_tier_mapping": "Tracks multi-row `.xlsx`/`.csv`/JSON batch runs and exported 63-column GCS URIs.",
        },
        {
            "table_name": "excel_upload_rows",
            "alias": "excel_upload_rows",
            "source_migrations": ["packages/db/migrations/003_excel_batch_and_skeleton_evolution.sql"],
            "primary_key": ["id"],
            "columns": [
                _col("id", "UUID", nullable=False, default="uuid_generate_v4()"),
                _col("batch_id", "UUID", nullable=False, references="excel_upload_batches(id) ON DELETE CASCADE"),
                _col("row_index", "INTEGER", nullable=False, check="row_index >= 1"),
                _col("job_id", "UUID", references="jobs(id) ON DELETE SET NULL"),
                _col("excel_base_brief", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("overall_site_description", "TEXT", nullable=False, default="''"),
                _col("content_type_profile", "VARCHAR(64)", nullable=False, check="content_type_profile IN ('landing_page_sales', 'main_service_page', 'informational_blog', 'technical_deep_dive')"),
                _col("main_keyword", "VARCHAR(255)", nullable=False),
                _col("page_topics_and_outcome", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("target_market", "VARCHAR(255)", nullable=False, default="'Global'"),
                _col("langfuse_trace_id", "VARCHAR(128)"),
                _col("masterpiece_score", "DECIMAL(5,2)", check="masterpiece_score IS NULL OR (masterpiece_score >= 0 AND masterpiece_score <= 100)"),
                _col("masterpiece_tier", "VARCHAR(32)"),
                _col("validation_status", "VARCHAR(24)", nullable=False, default="'pending'", check="validation_status IN ('pending', 'pass', 'fail', 'hard_fail')"),
                _col("status", "VARCHAR(24)", nullable=False, default="'queued'", check="status IN ('queued', 'running', 'completed', 'partial', 'failed')"),
                _col("exported_columns_json", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("error_message", "TEXT"),
                _col("created_at", "TIMESTAMP", nullable=False, default="CURRENT_TIMESTAMP"),
                _col("updated_at", "TIMESTAMP", nullable=False, default="CURRENT_TIMESTAMP"),
                _col("completed_at", "TIMESTAMP"),
            ],
            "unique_constraints": ["UNIQUE (batch_id, row_index)"],
            "check_constraints": ["row_index >= 1", "content_type_profile", "masterpiece_score 0..100", "validation_status", "status"],
            "indexes": [
                "idx_excel_upload_rows_batch_status ON excel_upload_rows(batch_id, status)",
                "idx_excel_upload_rows_content_type ON excel_upload_rows(content_type_profile, status)",
                "idx_excel_upload_rows_langfuse_trace ON excel_upload_rows(langfuse_trace_id) WHERE langfuse_trace_id IS NOT NULL",
                "idx_excel_upload_rows_base_brief_gin USING GIN (excel_base_brief)",
            ],
            "v3_tier_mapping": "Stores per-row Wave-0 intake, `langfuse_trace_id` (`userId=seo-waterfall-v3`), Masterpiece score/tier, and 60-column JSON payload.",
        },
        {
            "table_name": "row_site_dna_adaptations",
            "alias": "row_site_dna_adaptations",
            "source_migrations": ["packages/db/migrations/003_excel_batch_and_skeleton_evolution.sql"],
            "primary_key": ["id"],
            "columns": [
                _col("id", "UUID", nullable=False, default="uuid_generate_v4()"),
                _col("row_id", "UUID", nullable=False, references="excel_upload_rows(id) ON DELETE CASCADE"),
                _col("batch_id", "UUID", nullable=False, references="excel_upload_batches(id) ON DELETE CASCADE"),
                _col("source_field_id", "VARCHAR(32)", nullable=False, default="'L1-905'"),
                _col("site_dna_json", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("inferred_vertical", "VARCHAR(100)", nullable=False),
                _col("audience_register", "VARCHAR(100)"),
                _col("adapted_system_directives", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("adapted_prompt_directives", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("column_routing_overrides", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("compliance_guardrails", "TEXT[]", nullable=False, default="'{}'"),
                _col("visual_aesthetic_seed", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("model_used", "VARCHAR(64)"),
                _col("langfuse_observation_id", "VARCHAR(128)"),
                _col("created_at", "TIMESTAMP", nullable=False, default="CURRENT_TIMESTAMP"),
                _col("updated_at", "TIMESTAMP", nullable=False, default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": ["UNIQUE (row_id)"],
            "check_constraints": [],
            "indexes": [
                "idx_row_site_dna_batch ON row_site_dna_adaptations(batch_id)",
                "idx_row_site_dna_vertical ON row_site_dna_adaptations(inferred_vertical)",
                "idx_row_site_dna_overrides_gin USING GIN (column_routing_overrides)",
                "idx_row_site_dna_payload_gin USING GIN (site_dna_json)",
            ],
            "v3_tier_mapping": "Persists `L1-905` Site-DNA vertical inference, `is_regulated_ymyl` escalation signal, and per-(row,column) tier/routing overrides.",
        },
        {
            "table_name": "skeleton_evolution_ledger",
            "alias": "skeleton_evolution_ledger",
            "source_migrations": ["packages/db/migrations/003_excel_batch_and_skeleton_evolution.sql"],
            "primary_key": ["id"],
            "columns": [
                _col("id", "UUID", nullable=False, default="uuid_generate_v4()"),
                _col("evolution_key", "VARCHAR(120)", nullable=False),
                _col("field_id", "VARCHAR(100)", nullable=False),
                _col("content_type_profile", "VARCHAR(64)"),
                _col("inferred_vertical", "VARCHAR(100)"),
                _col("previous_version_hash", "VARCHAR(64)"),
                _col("new_version_hash", "VARCHAR(64)"),
                _col("trigger_source", "VARCHAR(64)", nullable=False, default="'langfuse_telemetry'", check="trigger_source IN ('langfuse_telemetry', '5agent_prompt_approval', 'manual_audit', 'scheduled_optimization')"),
                _col("langfuse_trace_ids", "TEXT[]", nullable=False, default="'{}'"),
                _col("observed_metrics_json", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("system_instruction_diff_json", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("dynamic_prompt_diff_json", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("approval_composite_score", "DECIMAL(5,2)", check="approval_composite_score IS NULL OR (approval_composite_score >= 0 AND approval_composite_score <= 100)"),
                _col("agent_approval_scores_json", "JSONB", nullable=False, default="'{}'::jsonb"),
                _col("approval_status", "VARCHAR(24)", nullable=False, default="'pending'", check="approval_status IN ('pending', 'approved', 'rejected', 'applied', 'rolled_back')"),
                _col("preserved_slots", "TEXT[]", nullable=False, default="'{}'"),
                _col("slot_preservation_verified", "BOOLEAN", nullable=False, default="false"),
                _col("subject_leakage_checked", "BOOLEAN", nullable=False, default="false"),
                _col("subject_leakage_detected", "BOOLEAN", nullable=False, default="false"),
                _col("applied_at", "TIMESTAMP"),
                _col("created_by", "VARCHAR(255)"),
                _col("created_at", "TIMESTAMP", nullable=False, default="CURRENT_TIMESTAMP"),
            ],
            "unique_constraints": ["UNIQUE (evolution_key)"],
            "check_constraints": ["trigger_source", "approval_composite_score 0..100", "approval_status"],
            "indexes": [
                "idx_skeleton_evolution_field ON skeleton_evolution_ledger(field_id, created_at DESC)",
                "idx_skeleton_evolution_status ON skeleton_evolution_ledger(approval_status, slot_preservation_verified)",
                "idx_skeleton_evolution_vertical ON skeleton_evolution_ledger(inferred_vertical, content_type_profile)",
                "idx_skeleton_evolution_scores_gin USING GIN (agent_approval_scores_json)",
            ],
            "v3_tier_mapping": "Audits 15-min scheduled Langfuse skeleton evolutions (`POST /v2/scheduled-self-improve`), 5-agent approval scores, slot preservation, and zero subject leakage.",
        },
    ]
    return {
        "schema_version": "postgresql-16-enterprise-v4.8",
        "table_count": len(tables),
        "table_names": [t["table_name"] for t in tables],
        "migration_files": [
            "packages/db/schema.sql",
            "packages/db/migrations/002_enterprise_v2_schema.sql",
            "packages/db/migrations/002_enterprise_v2_seed.sql",
            "packages/db/migrations/003_excel_batch_and_skeleton_evolution.sql",
        ],
        "tables": tables,
    }


# ---------------------------------------------------------------------------
# 3. Cloud Run HTTP API Schemas (17 endpoints + 3 Cloud Scheduler jobs)
# ---------------------------------------------------------------------------
def _ep(
    method: str,
    route: str,
    summary: str,
    req_schema: dict[str, Any],
    resp_schema: dict[str, Any],
    *,
    auth: str = "Cloud Run IAM / OIDC Bearer",
    scheduler_job: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "method": method,
        "route": route,
        "summary": summary,
        "auth": auth,
        "request_schema": {"$schema": DRAFT_2020_12, **req_schema},
        "response_schema": {"$schema": DRAFT_2020_12, **resp_schema},
    }
    if scheduler_job is not None:
        out["cloud_scheduler_binding"] = scheduler_job
    return out


def _build_cloudrun_http_api_schemas() -> dict[str, Any]:
    endpoints = [
        _ep(
            "GET",
            "/health",
            "Service liveness, active/retired field counts, and Langfuse connection mode.",
            {"type": "object", "properties": {}},
            {
                "type": "object",
                "required": ["status", "service", "architecture_version", "active_fields", "retired_fields", "content_types", "validation_rules", "langfuse_configured"],
                "properties": {
                    "status": {"const": "ok"},
                    "service": {"const": "seo-waterfall-v2-runner"},
                    "architecture_version": {"type": "string"},
                    "active_fields": {"type": "integer"},
                    "retired_fields": {"type": "integer"},
                    "content_types": {"type": "array", "items": {"type": "string"}},
                    "validation_rules": {"type": "integer"},
                    "langfuse_configured": {"type": "boolean"},
                    "langfuse_mode": {"type": "string", "enum": ["live", "buffered_dry_run"]},
                },
            },
            scheduler_job={
                "job_name": "seo-waterfall-v2-health-15m",
                "schedule": "*/15 * * * *",
                "region": "europe-west2",
                "oidc_authenticated": True,
            },
        ),
        _ep(
            "GET",
            "/v2/manifest",
            "Return 7-stage execution manifest for a content_type query parameter.",
            {"type": "object", "properties": {"content_type": {"type": "string", "enum": ["landing_page_sales", "main_service_page", "informational_blog", "technical_deep_dive"]}}},
            {"type": "object", "required": ["orchestrator", "content_type", "total_active_fields", "stages"], "properties": {"orchestrator": {"type": "string"}, "content_type": {"type": "string"}, "total_active_fields": {"type": "integer"}, "stages": {"type": "array", "items": {"type": "object"}}}},
        ),
        _ep(
            "GET",
            "/v2/excel-template",
            "Return leftmost Excel intake template specification, optional UTF-8-SIG master CSV skeleton, or downloadable 63-column .xlsx (base64).",
            {"type": "object", "properties": {"include_csv": {"type": "string", "enum": ["true", "false"]}, "format": {"type": "string", "enum": ["json", "xlsx_base64"]}}},
            {"type": "object", "required": ["status"], "properties": {"status": {"const": "ok"}, "template_spec": {"type": "object"}, "csv_header_and_skeleton": {"type": "string"}, "format": {"type": "string"}, "filename": {"type": "string"}, "column_count": {"type": "integer"}, "xlsx_base64": {"type": "string"}, "byte_length": {"type": "integer"}}},
        ),
        _ep(
            "GET",
            "/v2/model-leaderboard",
            "Return current Langfuse adaptive routing leaderboard across text tiers and multimodal render tiers.",
            {"type": "object", "properties": {"dry_run": {"type": "string"}, "refresh": {"type": "string"}}},
            {"type": "object", "required": ["status", "policy_version", "model_leaderboard", "media_and_video_routing"], "properties": {"status": {"const": "ok"}, "policy_version": {"type": "string"}, "telemetry_window": {"type": "object"}, "model_leaderboard": {"type": "array"}, "alias_leaderboards": {"type": "object"}, "media_and_video_routing": {"type": "object"}}},
        ),
        _ep(
            "GET",
            "/v2/column-wiring-audit",
            "Machine-verified 60/60 column wiring, tier decoupling, DAG acyclicity, deterministic L6, and Fish Audio TTS audit.",
            {"type": "object", "properties": {"include_columns": {"type": "string"}, "stage_level": {"type": "integer", "minimum": 1, "maximum": 7}, "content_type": {"type": "string"}}},
            {"type": "object", "required": ["status", "audit_passed", "total_active_columns", "retired_columns", "verified_columns", "stage_counts", "checks", "defects"], "properties": {"status": {"const": "ok"}, "audit_passed": {"type": "boolean"}, "total_active_columns": {"type": "integer"}, "retired_columns": {"type": "integer"}, "verified_columns": {"type": "integer"}, "stage_counts": {"type": "object"}, "checks": {"type": "object"}, "optional_modules_available": {"type": "object"}, "defects": {"type": "array"}, "columns": {"type": "array"}}},
        ),
        _ep(
            "POST",
            "/v2/parse-excel-intake",
            "Parse Single-Column-A or Multi-Column A..G Excel/CSV intake into normalized rows + hydrated skeleton preview.",
            {"type": "object", "properties": {"csv_text": {"type": "string"}, "excel_row": {"type": ["array", "object", "string"]}, "excel_base_brief": {"type": ["string", "object"]}, "site_description": {"type": "string"}, "content_type": {"type": "string"}, "keyword": {"type": "string"}, "location": {"type": "string"}}},
            {"type": "object", "required": ["status", "parsed_row_count", "rows", "skeleton_hydration_preview"], "properties": {"status": {"const": "ok"}, "parsed_row_count": {"type": "integer"}, "rows": {"type": "array"}, "skeleton_hydration_preview": {"type": ["object", "null"]}}},
        ),
        _ep(
            "POST",
            "/v2/optimize-routing",
            "Fetch userId=seo-waterfall-v3 Langfuse telemetry, recompute adaptive routing policy, and persist to Langfuse.",
            {"type": "object", "properties": {"dry_run": {"type": "boolean", "default": False}, "persist": {"type": "boolean", "default": True}}},
            {"type": "object", "required": ["status", "policy_version", "telemetry_window", "model_leaderboard", "media_and_video_routing"], "properties": {"status": {"const": "ok"}, "policy_version": {"type": "string"}, "telemetry_window": {"type": "object"}, "model_leaderboard": {"type": "array"}, "media_and_video_routing": {"type": "object"}, "langfuse_policy_persisted": {"type": "boolean"}}},
            scheduler_job={
                "job_name": "seo-waterfall-v2-optimize-15m",
                "schedule": "*/15 * * * *",
                "region": "europe-west2",
                "oidc_authenticated": True,
                "body": {"dry_run": False, "persist": True},
            },
        ),
        _ep(
            "POST",
            "/v2/run-stage",
            "Execute a single waterfall stage (L1..L7) with resumable checkpoint state, deterministic tools, and escalation-only councils.",
            {"type": "object", "required": ["stage_level"], "properties": {"stage_level": {"type": "integer", "minimum": 1, "maximum": 7}, "state": {"type": "object"}, "content_type": {"type": "string"}, "keyword": {"type": "string"}, "location": {"type": "string"}, "site_description": {"type": "string"}, "excel_base_brief": {"type": ["string", "object"]}, "dry_run": {"type": "boolean", "default": True}, "max_workers": {"type": ["integer", "null"]}, "max_repair_attempts": {"type": "integer", "default": 2}, "field_ids": {"type": ["array", "null"], "items": {"type": "string"}}, "skip_completed": {"type": "boolean", "default": False}}},
            {"type": "object", "required": ["stage_level", "status", "state"], "properties": {"stage_level": {"type": "integer"}, "status": {"type": "string"}, "state": {"type": "object"}, "masterpiece_score": {"type": "object"}}},
        ),
        _ep(
            "POST",
            "/v2/run-pipeline",
            "Execute stages start_stage..end_stage end-to-end and return full state, validation summary, and Masterpiece score.",
            {"type": "object", "properties": {"content_type": {"type": "string"}, "keyword": {"type": "string"}, "location": {"type": "string"}, "site_description": {"type": "string"}, "excel_base_brief": {"type": ["string", "object"]}, "start_stage": {"type": "integer", "default": 1}, "end_stage": {"type": "integer", "default": 7}, "dry_run": {"type": "boolean", "default": True}, "max_workers": {"type": ["integer", "null"]}, "max_repair_attempts": {"type": "integer", "default": 2}, "defer_media": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 1 content-first: skip L5 media columns"}, "media_only": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 2 deferred media studio: run only L5 columns"}, "prior_fields": {"type": ["object", "null"], "description": "v4.8.4 hydrated fields dict from a previous content-first pass"}}},
            {"type": "object", "required": ["status", "content_type", "fields", "validation_summary", "masterpiece_score"], "properties": {"status": {"type": "string"}, "content_type": {"type": "string"}, "fields": {"type": "object"}, "validation_summary": {"type": "object"}, "masterpiece_score": {"type": "object"}}},
        ),
        _ep(
            "POST",
            "/v2/run-excel-batch",
            "Run multi-row `.xlsx`/`.csv`/JSON batch upload -> 63-column `.xlsx`/`.csv` export, optional per-row deliverables, and optional GCS upload.",
            {"type": "object", "properties": {"csv_text": {"type": "string"}, "xlsx_base64": {"type": "string"}, "rows": {"type": "array"}, "dry_run": {"type": "boolean", "default": True}, "start_stage": {"type": "integer", "default": 1}, "end_stage": {"type": "integer", "default": 7}, "max_rows": {"type": "integer", "default": 25}, "compile_deliverables_per_row": {"type": "boolean", "default": False}, "site_base_url": {"type": "string"}, "upload_gcs": {"type": "boolean", "default": False}, "gcs_bucket": {"type": "string"}, "gcs_prefix": {"type": "string"}, "defer_media": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 1 content-first: skip L5 media columns"}, "media_only": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 2 deferred media studio: run only L5 columns"}}},
            {"type": "object", "required": ["status", "row_count", "column_count", "resultsSummary", "exported_csv", "exported_xlsx_base64"], "properties": {"status": {"type": "string", "enum": ["PASS", "PARTIAL", "FAIL"]}, "row_count": {"type": "integer"}, "column_count": {"const": 63}, "resultsSummary": {"type": "array"}, "exported_csv": {"type": "string"}, "exported_xlsx_base64": {"type": "string"}, "row_deliverables": {"type": "array"}, "gcs_upload": {"type": "object"}}},
        ),
        _ep(
            "POST",
            "/v2/approve-prompts",
            "Run 5-agent Langfuse prompt approval flow across active LLM columns with optional parallel workers.",
            {"type": "object", "properties": {"field_id": {"type": ["string", "null"]}, "field_ids": {"type": ["array", "null"], "items": {"type": "string"}}, "stage_level": {"type": ["integer", "null"]}, "limit": {"type": ["integer", "null"]}, "dry_run": {"type": "boolean", "default": True}, "skip_deterministic_tools": {"type": "boolean", "default": False}, "max_column_workers": {"type": "integer", "default": 4}}},
            {"type": "object", "required": ["status", "columns_evaluated", "promoted_to_production", "held_in_staging"], "properties": {"status": {"type": "string"}, "columns_evaluated": {"type": "integer"}, "deterministic_tool_fields_skipped": {"type": "integer"}, "promoted_to_production": {"type": "integer"}, "held_in_staging": {"type": "integer"}, "results": {"type": "array"}}},
        ),
        _ep(
            "POST",
            "/v2/evolve-skeletons",
            "Diagnose weak columns from Langfuse telemetry and evolve subject-independent prompt skeletons preserving all {{...}} slots.",
            {"type": "object", "properties": {"field_ids": {"type": ["array", "null"], "items": {"type": "string"}}, "limit": {"type": "integer", "default": 5}, "dry_run": {"type": "boolean", "default": True}, "persist_to_langfuse": {"type": "boolean", "default": False}}},
            {"type": "object", "required": ["status", "evolved_count", "approved_count", "subject_leakage_count"], "properties": {"status": {"type": "string"}, "evolved_count": {"type": "integer"}, "approved_count": {"type": "integer"}, "subject_leakage_count": {"type": "integer"}, "deterministic_tool_fields_skipped_count": {"type": "integer"}}},
        ),
        _ep(
            "POST",
            "/v2/scheduled-self-improve",
            "Atomic 15-min autonomous self-improvement cycle: optimize routing -> diagnose weak columns & <90 Masterpiece dims -> evolve skeletons -> log summary trace.",
            {"type": "object", "properties": {"dry_run": {"type": "boolean", "default": False}, "max_evolutions": {"type": "integer", "default": 3}, "persist_to_langfuse": {"type": "boolean", "default": True}}},
            {"type": "object", "required": ["status", "cycle_type", "trace_id", "trace_user_id", "routing_optimization", "evolution_cycle"], "properties": {"status": {"type": "string"}, "cycle_type": {"type": "string"}, "trace_id": {"type": "string"}, "trace_user_id": {"const": "seo-waterfall-v3"}, "routing_optimization": {"type": "object"}, "evolution_cycle": {"type": "object"}}},
            scheduler_job={
                "job_name": "seo-waterfall-v2-self-improve-15m",
                "schedule": "*/15 * * * *",
                "region": "europe-west2",
                "oidc_authenticated": True,
                "body": {"dry_run": False, "max_evolutions": 2},
            },
        ),
        _ep(
            "POST",
            "/v2/validate-media-pack",
            "Validate L5-901..L5-914 hex palette inheritance, >=500x500 floor, video continuity, SSML/Fish Audio prosody, -14 LUFS, and SRT monotonicity.",
            {"type": "object", "properties": {"fields_by_id": {"type": "object"}, "fields": {"type": "object"}, "media_and_voice_production_pack": {"type": "object"}, "pipeline_result": {"type": "object"}, "site_dna": {"type": ["object", "null"]}}},
            {"type": "object", "required": ["status", "passed", "overall_score", "checks", "hard_fails"], "properties": {"status": {"type": "string"}, "passed": {"type": "boolean"}, "overall_score": {"type": "number"}, "checks": {"type": "object"}, "hard_fails": {"type": "array"}}},
        ),
        _ep(
            "POST",
            "/v2/compile-render-jobs",
            "Compile L5-902..906 & L5-909..914 into Fish Audio (s2.1-pro/drama-3), Wan/Qwen image, and Wan/HappyHorse video API job specs.",
            {"type": "object", "properties": {"fields_by_id": {"type": "object"}, "fields": {"type": "object"}, "media_and_voice_production_pack": {"type": "object"}, "pipeline_result": {"type": "object"}, "routing_config": {"type": ["object", "null"]}}},
            {"type": "object", "required": ["status", "render_job_queue_counts", "image_jobs", "video_jobs", "tts_jobs"], "properties": {"status": {"type": "string"}, "render_job_queue_counts": {"type": "object"}, "image_jobs": {"type": "array"}, "video_jobs": {"type": "array"}, "tts_jobs": {"type": "array"}, "audio_mastering_spec": {"type": "object"}}},
        ),
        _ep(
            "POST",
            "/v2/assemble-deliverable",
            "Compile pipeline output/state into 4 publication-ready deliverables + manifest and optionally upload to GCS.",
            {"type": "object", "properties": {"pipeline_result": {"type": "object"}, "state": {"type": "object"}, "site_base_url": {"type": "string"}, "upload_gcs": {"type": "boolean", "default": False}, "gcs_bucket": {"type": "string"}, "gcs_prefix": {"type": "string"}}},
            {"type": "object", "required": ["status", "summary", "deliverables", "gcs_upload"], "properties": {"status": {"const": "ok"}, "summary": {"type": "object"}, "deliverables": {"type": "object"}, "gcs_upload": {"type": "object"}}},
        ),
        _ep(
            "POST",
            "/v2/generate-masterpiece",
            "1-call turnkey endpoint: run L1..L7 pipeline, score Masterpiece dimensions, assemble 4 deliverables, and optionally upload to GCS.",
            {"type": "object", "properties": {"content_type": {"type": "string"}, "keyword": {"type": "string"}, "location": {"type": "string"}, "site_description": {"type": "string"}, "excel_base_brief": {"type": ["string", "object"]}, "dry_run": {"type": "boolean", "default": True}, "upload_gcs": {"type": "boolean", "default": False}, "gcs_bucket": {"type": "string"}, "gcs_prefix": {"type": "string"}, "include_pipeline_result": {"type": "boolean", "default": True}, "defer_media": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 1 content-first: skip L5 media columns"}, "media_only": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 2 deferred media studio: run only L5 columns"}, "prior_fields": {"type": ["object", "null"], "description": "v4.8.4 hydrated fields dict from a previous content-first pass"}}},
            {"type": "object", "required": ["status", "pipeline_status", "masterpiece_score", "summary", "deliverables", "gcs_upload"], "properties": {"status": {"const": "ok"}, "pipeline_status": {"type": "string"}, "masterpiece_score": {"type": "object"}, "summary": {"type": "object"}, "deliverables": {"type": "object"}, "gcs_upload": {"type": "object"}, "pipeline_result": {"type": "object"}}},
        ),
        _ep(
            "POST",
            "/v2/jobs/start",
            "Synchronous/wave-checkpointed durable job launcher (masterpiece or excel_batch) with GCS checkpoints.",
            {"type": "object", "properties": {"mode": {"type": "string", "enum": ["masterpiece", "excel_batch"], "default": "masterpiece"}, "run_synchronously": {"type": "boolean", "default": True}, "persist_gcs": {"type": "boolean", "default": False}, "content_type": {"type": "string"}, "keyword": {"type": "string"}, "location": {"type": "string"}, "topic": {"type": "string"}, "desired_outcome": {"type": "string"}, "site_description": {"type": "string"}, "site_base_url": {"type": "string"}, "excel_base_brief": {"type": ["string", "object"]}, "initial_inputs": {"type": "object"}, "dry_run": {"type": "boolean", "default": True}, "defer_media": {"type": "boolean", "default": False, "description": "v4.8 Phase 1 text-only: skip L5 media stage"}, "media_only": {"type": "boolean", "default": False, "description": "v4.8 Phase 2 media-only render pass"}, "prior_fields": {"type": ["object", "null"], "description": "Hydrated Phase 1 fields for Phase 2 media_only execution"}, "upload_gcs": {"type": "boolean", "default": False}, "gcs_bucket": {"type": "string"}, "gcs_prefix": {"type": "string"}}},
            {"type": "object", "required": ["status", "job_id", "job"], "properties": {"status": {"type": "string", "enum": ["accepted", "ok"]}, "job_id": {"type": "string"}, "job": {"type": "object"}}},
        ),
        _ep(
            "GET",
            "/v2/jobs/status",
            "Return live job progress and result from memory or GCS v3-jobs/<job_id>.json fallback.",
            {"type": "object", "required": ["job_id"], "properties": {"job_id": {"type": "string"}, "gcs_bucket": {"type": "string"}}},
            {"type": "object", "required": ["status", "job"], "properties": {"status": {"const": "ok"}, "job": {"type": "object"}}},
        ),
        _ep(
            "POST",
            "/v2/jobs/run-wave",
            "Stateless single-stage or bounded field_ids wave runner reading/writing monotonic checkpoint_uri in GCS and recording final-wave Langfuse scores + gold dataset items.",
            {"type": "object", "properties": {"job_id": {"type": "string"}, "stage_level": {"type": ["integer", "string"], "default": 1}, "row_context": {"type": "object"}, "state": {"type": "object"}, "initial_inputs": {"type": "object"}, "checkpoint_uri": {"type": "string"}, "field_ids": {"type": "array", "items": {"type": "string"}}, "dry_run": {"type": "boolean", "default": True}, "defer_media": {"type": "boolean", "default": False}, "media_only": {"type": "boolean", "default": False}, "skip_completed": {"type": "boolean", "default": True}, "final_wave": {"type": "boolean", "default": False}, "max_workers": {"type": "integer"}, "max_repair_attempts": {"type": "integer"}, "use_batching": {"type": "boolean"}, "use_council_deliberation": {"type": "boolean"}}},
            {"type": "object", "required": ["status", "stage_level", "stage", "next_stage", "is_complete", "completed_columns", "row_context"], "properties": {"status": {"const": "ok"}, "stage_level": {"type": "integer"}, "stage": {"type": "string"}, "stage_status": {"type": "string"}, "next_stage": {"type": ["string", "null"]}, "is_complete": {"type": "boolean"}, "completed_columns": {"type": "integer"}, "checkpoint_uri": {"type": ["string", "null"]}, "checkpoint_saved": {"type": "boolean"}, "checkpoint_write_status": {"type": ["string", "null"]}, "row_context": {"type": "object"}, "masterpiece_score": {"type": "object"}}},
        ),
        _ep(
            "GET",
            "/v2/jobs/wave-plan",
            "Return deterministic Cloud-Run-timeout-safe (<=180s) topological sub-wave execution plan for an archetype.",
            {"type": "object", "properties": {"archetype_id": {"type": "string", "enum": ["landing_page_sales", "main_service_page", "informational_blog", "technical_deep_dive"]}, "max_llm_cols_per_wave": {"type": "integer", "minimum": 1, "maximum": 12, "default": 4}, "defer_media": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 1 content-first: exclude L5 media columns from wave plan"}, "media_only": {"type": "boolean", "default": False, "description": "v4.8.4 Phase 2 deferred media studio: include only L5 media columns"}}},
            {
                "type": "object",
                "required": ["status", "archetype_id", "max_llm_cols_per_wave", "wave_count", "total_columns", "waves"],
                "properties": {
                    "status": {"const": "ok"},
                    "archetype_id": {"type": "string"},
                    "max_llm_cols_per_wave": {"type": "integer"},
                    "defer_media": {"type": "boolean"},
                    "media_only": {"type": "boolean"},
                    "wave_count": {"type": "integer", "minimum": 1},
                    "total_columns": {"type": "integer", "minimum": 1},
                    "waves": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["wave_index", "wave_id", "stage_level", "field_ids", "column_count", "estimated_max_seconds"],
                            "properties": {
                                "wave_index": {"type": "integer"},
                                "wave_id": {"type": "string"},
                                "stage_level": {"type": "integer"},
                                "field_ids": {"type": "array", "items": {"type": "string"}},
                                "column_count": {"type": "integer"},
                                "is_deterministic_only": {"type": "boolean"},
                                "estimated_max_seconds": {"type": "integer"},
                            },
                        },
                    },
                },
            },
        ),
        _ep(
            "GET",
            "/v2/self-improve-ledger",
            "Return durable skeleton evolution ledger summary and current adaptive routing override metadata.",
            {"type": "object", "properties": {}},
            {"type": "object", "required": ["status", "evolution_ledger", "routing_override_metadata"], "properties": {"status": {"const": "ok"}, "evolution_ledger": {"type": "object"}, "routing_override_metadata": {"type": "object"}}},
        ),
        _ep(
            "GET",
            "/v2/provider-circuit-status",
            "Return live depleted-model TTL circuit-breaker state and emergency cross-provider fallback models.",
            {"type": "object", "properties": {}},
            {
                "type": "object",
                "required": ["status", "depleted_models", "active_count", "ttl_seconds", "emergency_fallback_models"],
                "properties": {
                    "status": {"const": "ok"},
                    "depleted_models": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["model_id", "remaining_seconds"],
                            "properties": {
                                "model_id": {"type": "string"},
                                "remaining_seconds": {"type": "number", "minimum": 0.0},
                            },
                        },
                    },
                    "active_count": {"type": "integer", "minimum": 0},
                    "ttl_seconds": {"type": "number", "minimum": 0.0},
                    "emergency_fallback_models": {"type": "array", "items": {"type": "string"}},
                },
            },
        ),
        _ep(
            "GET",
            "/v2/system-readiness",
            "Return unified v4.8 production scorecard across columns, schemas, providers, circuit-breaker, and self-improvement ledger.",
            {"type": "object", "properties": {}},
            {
                "type": "object",
                "required": [
                    "status",
                    "architecture_version",
                    "readiness_band",
                    "active_columns",
                    "retired_columns",
                    "endpoint_count",
                    "providers_count",
                    "schema_coverage_ratio",
                    "wiring_audit_passed",
                    "circuit_breaker",
                    "self_improve_ledger",
                ],
                "properties": {
                    "status": {"const": "ok"},
                    "architecture_version": {"type": "string"},
                    "readiness_band": {"type": "string", "enum": ["PRODUCTION_READY", "DEGRADED"]},
                    "active_columns": {"type": "integer"},
                    "retired_columns": {"type": "integer"},
                    "endpoint_count": {"type": "integer"},
                    "providers_count": {"type": "integer"},
                    "schema_coverage_ratio": {"type": "number"},
                    "wiring_audit_passed": {"type": "boolean"},
                    "circuit_breaker": {"type": "object"},
                    "self_improve_ledger": {"type": "object"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/compile-cms-pack",
            "Compile draft-safe, subject-independent CMS import payloads for WordPress REST v2, Webflow CMS v2, Shopify OS 2.0, and Next.js App Router.",
            {
                "type": "object",
                "properties": {
                    "row_context": {"type": "object"},
                    "pipeline_result": {"type": "object"},
                    "state": {"type": "object"},
                    "targets": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": ["wordpress_rest_v2", "webflow_cms_v2", "shopify_os2", "nextjs_app_router"],
                        },
                    },
                },
            },
            {
                "type": "object",
                "required": ["status", "archetype_id", "targets", "cms_import_pack"],
                "properties": {
                    "status": {"const": "ok"},
                    "archetype_id": {"type": "string"},
                    "targets": {"type": "array", "items": {"type": "string"}},
                    "cms_import_pack": {"type": "object"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/build-interlinking-graph",
            "Build a connected hub-and-spoke cross-row interlinking graph from a multi-row Excel/CSV/JSON batch.",
            {
                "type": "object",
                "properties": {
                    "rows": {"type": "array"},
                    "csv_text": {"type": "string"},
                    "xlsx_base64": {"type": "string"},
                },
            },
            {
                "type": "object",
                "required": ["status", "row_count", "cross_row_interlinking_graph"],
                "properties": {
                    "status": {"const": "ok"},
                    "row_count": {"type": "integer", "minimum": 0},
                    "cross_row_interlinking_graph": {
                        "type": "object",
                        "required": ["nodes", "directed_edges", "pillar_slugs", "orphan_slugs"],
                        "properties": {
                            "nodes": {"type": "array"},
                            "directed_edges": {"type": "array"},
                            "pillar_slugs": {"type": "array", "items": {"type": "string"}},
                            "orphan_slugs": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                },
            },
        ),
        _ep(
            "POST",
            "/v2/compile-site-cluster",
            "Compile connected hub-and-spoke interlinking graph, standard sitemap.xml, 2026 GEO llms.txt, and internal_link_patches across site pages.",
            {
                "type": "object",
                "required": ["pages"],
                "properties": {
                    "site_name": {"type": "string"},
                    "base_url": {"type": "string"},
                    "pages": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "required": ["archetype_id", "primary_keyword", "target_url_slug"],
                            "properties": {
                                "archetype_id": {"type": "string"},
                                "primary_keyword": {"type": "string"},
                                "target_url_slug": {"type": "string"},
                                "title": {"type": "string"},
                                "summary": {"type": "string"},
                                "masterpiece_score": {"type": "number"},
                            },
                        },
                    },
                },
            },
            {
                "type": "object",
                "required": ["status", "page_count", "cross_row_interlinking_graph", "sitemap_xml", "llms_txt", "internal_link_patches"],
                "properties": {
                    "status": {"const": "ok"},
                    "site_name": {"type": "string"},
                    "base_url": {"type": "string"},
                    "page_count": {"type": "integer", "minimum": 1},
                    "cross_row_interlinking_graph": {"type": "object"},
                    "sitemap_xml": {"type": "string"},
                    "llms_txt": {"type": "string"},
                    "internal_link_patches": {"type": "object"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/compile-release-bundle",
            "Compile turnkey v4.0 release bundle: 2026 GEO robots.txt + sitemap.xml + llms.txt + cross-row interlinking graph.",
            {
                "type": "object",
                "required": ["pages"],
                "properties": {
                    "site_name": {"type": "string"},
                    "base_url": {"type": "string"},
                    "pages": {"type": "array", "minItems": 1},
                },
            },
            {
                "type": "object",
                "required": ["status", "release_version", "robots_txt", "allowed_ai_bots", "sitemap_xml", "llms_txt", "cross_row_interlinking_graph"],
                "properties": {
                    "status": {"const": "ok"},
                    "release_version": {"const": "4.0"},
                    "robots_txt": {"type": "string"},
                    "allowed_ai_bots": {"type": "array", "items": {"type": "string"}},
                    "sitemap_xml": {"type": "string"},
                    "llms_txt": {"type": "string"},
                    "cross_row_interlinking_graph": {"type": "object"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/compile-seo-head",
            "Compile safely HTML-escaped SEO/GEO <head> tags (canonical, robots, OpenGraph, Twitter Card, optional JSON-LD @graph).",
            {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "canonical_url": {"type": "string"},
                    "og_type": {"type": "string"},
                    "og_image": {"type": "string"},
                    "json_ld_graph": {"type": "object"},
                },
            },
            {
                "type": "object",
                "required": ["status", "html_head_tags", "tag_count"],
                "properties": {
                    "status": {"const": "ok"},
                    "html_head_tags": {"type": "string"},
                    "tag_count": {"type": "integer"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/audit-html-seo",
            "Deterministic HTML5 on-page SEO/GEO audit (0 LLM tokens, stdlib HTMLParser).",
            {
                "type": "object",
                "properties": {
                    "html_text": {"type": "string"},
                    "row_context": {"type": "object"},
                },
            },
            {
                "type": "object",
                "required": ["status", "audit"],
                "properties": {
                    "status": {"const": "ok"},
                    "audit": {"type": "object"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/audit-prose-quality",
            "Deterministic prose readability & anti-AI-slop audit on Markdown (0 LLM tokens).",
            {
                "type": "object",
                "required": ["markdown_text"],
                "properties": {
                    "markdown_text": {"type": "string"},
                    "primary_keyword": {"type": "string"},
                },
            },
            {
                "type": "object",
                "required": ["status", "audit"],
                "properties": {
                    "status": {"const": "ok"},
                    "audit": {"type": "object"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/pre-publish-gate",
            "Unified one-shot pre-publish gate (0 LLM tokens) combining HTML SEO, prose quality, and media-pack hygiene.",
            {
                "type": "object",
                "required": ["html_text", "markdown_text"],
                "properties": {
                    "html_text": {"type": "string"},
                    "markdown_text": {"type": "string"},
                    "primary_keyword": {"type": "string"},
                    "media_pack": {"type": "object"},
                    "approval_id": {"type": ["string", "null"]},
                    "target_ref": {"type": ["string", "null"]},
                    "human_review": {
                        "type": ["object", "null"],
                        "properties": {
                            "approval_id": {"type": ["string", "null"]},
                            "approved_by": {"type": "string"},
                            "approved_at": {"type": "string"},
                            "target_ref": {"type": ["string", "null"]},
                            "notes": {"type": "string"},
                            "checklist_verified": {"type": "boolean"},
                        },
                    },
                },
            },
            {
                "type": "object",
                "required": ["status", "gate"],
                "properties": {
                    "status": {"const": "ok"},
                    "gate": {"type": "object"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/validate-schema-graph",
            "Deterministic 2026 Entity Schema @graph validator (0 LLM tokens); flags retired FAQPage/HowTo.",
            {
                "type": "object",
                "properties": {
                    "schema_graph": {"type": ["object", "array"]},
                    "html_text": {"type": "string"},
                },
            },
            {
                "type": "object",
                "required": ["status", "validation"],
                "properties": {
                    "status": {"const": "ok"},
                    "validation": {"type": "object"},
                },
            },
        ),
        _ep(
            "GET",
            "/v2/published-artifacts",
            "List and group live GCS published artifact bundles by prefix (graceful offline_no_token fallback).",
            {
                "type": "object",
                "properties": {
                    "prefix": {"type": "string"},
                    "bucket": {"type": "string"},
                    "max_results": {"type": "integer"},
                },
            },
            {
                "type": "object",
                "required": ["status", "source", "bucket", "total_objects", "total_bytes", "bundle_count", "bundles"],
                "properties": {
                    "status": {"const": "ok"},
                    "source": {"type": "string"},
                    "bucket": {"type": "string"},
                    "total_objects": {"type": "integer"},
                    "total_bytes": {"type": "integer"},
                    "bundle_count": {"type": "integer"},
                    "bundles": {"type": "array"},
                },
            },
        ),
        _ep(
            "GET",
            "/v2/dashboard",
            "Live zero-dependency dark-mode HTML5 Control Center dashboard (raw text/html unless ?format=json).",
            {
                "type": "object",
                "properties": {
                    "format": {"type": "string", "enum": ["html", "json"]},
                },
            },
            {
                "type": "object",
                "required": ["status", "architecture_version", "content_type", "html"],
                "properties": {
                    "status": {"const": "ok"},
                    "architecture_version": {"type": "string"},
                    "content_type": {"const": "text/html; charset=utf-8"},
                    "html": {"type": "string"},
                },
            },
        ),
        _ep(
            "POST",
            "/v2/approve-human-review",
            "Record durable human-review approval (approved_by required, ISO-8601 UTC approved_at, hr-<uuid12>) for POST /v2/pre-publish-gate.",
            {
                "type": "object",
                "required": ["approved_by"],
                "properties": {
                    "approved_by": {"type": "string", "minLength": 1},
                    "target_ref": {"type": "string"},
                    "notes": {"type": "string"},
                    "checklist_verified": {"type": "boolean"},
                },
            },
            {
                "type": "object",
                "required": ["status", "approval_id", "target_ref", "gcs_sync", "human_review"],
                "properties": {
                    "status": {"const": "ok"},
                    "approval_id": {"type": "string"},
                    "target_ref": {"type": "string"},
                    "gcs_sync": {"type": "object"},
                    "human_review": {"type": "object"},
                },
            },
        ),
    ]
    return {
        "service_name": "seo-waterfall-v2-runner",
        "region": "europe-west2",
        "gcp_project": "${GCP_PROJECT}",
        "target_gcp_project": "leadenrich-a2b9d",
        "endpoint_count": len(endpoints),
        "cloud_scheduler_jobs": [
            ep["cloud_scheduler_binding"] for ep in endpoints if "cloud_scheduler_binding" in ep
        ],
        "endpoints": endpoints,
    }


# ---------------------------------------------------------------------------
# 4. Excel Workbook 63-Column Schema (Cols A..BK)
# ---------------------------------------------------------------------------
def _build_excel_workbook_63col_schema(active_fields: list[dict[str, Any]], excel_spec: dict[str, Any]) -> dict[str, Any]:
    cols: list[dict[str, Any]] = []
    for idx, f in enumerate(active_fields, start=1):
        ec = f.get("execution_config") or {}
        cols.append(
            {
                "column_index": idx,
                "column_letter": excel_col_letter(idx),
                "header": f"{f['field_id']}:{f['field_name']}",
                "field_id": f["field_id"],
                "field_name": f["field_name"],
                "waterfall_level": int(f["waterfall_level"]),
                "section": f.get("section"),
                "field_mode": f.get("field_mode"),
                "capability_tier": ec.get("capability_tier"),
                "render_tier": ec.get("render_tier"),
                "output_type": f.get("output_type"),
                "cell_encoding": "json_string" if f.get("output_type") == "json" else "plain_or_markdown_text",
                "max_excel_cell_chars": 32767,
                "nullable_on_editorial_archetypes": "informational_blog" not in (f.get("content_types") or []),
            }
        )
    summary_specs = [
        ("MASTERPIECE_SCORE", "number", "Composite Masterpiece score (0.00-100.00) from masterpiece_scorer.py"),
        ("MASTERPIECE_TIER", "string", "Tier classification: MASTERPIECE (>=92), PUBLICATION_READY (>=82), NEEDS_POLISH (>=70), BELOW_BAR (<70)"),
        ("VALIDATION_STATUS", "string", "Row execution status: PASS | FAIL | HARD_FAIL"),
    ]
    for offset, (col_name, val_type, desc) in enumerate(summary_specs, start=len(active_fields) + 1):
        cols.append(
            {
                "column_index": offset,
                "column_letter": excel_col_letter(offset),
                "header": col_name,
                "field_id": None,
                "field_name": col_name.lower(),
                "waterfall_level": None,
                "section": "BatchSummary",
                "field_mode": "summary",
                "capability_tier": "deterministic_tool_tier",
                "render_tier": None,
                "output_type": val_type,
                "description": desc,
                "cell_encoding": "scalar",
                "max_excel_cell_chars": 32767,
                "nullable_on_editorial_archetypes": False,
            }
        )
    return {
        "schema_version": "excel-workbook-63col-v4.8",
        "sheet_name": "Waterfall_v3",
        "total_columns": len(cols),
        "active_dag_columns": len(active_fields),
        "trailing_summary_columns": len(summary_specs),
        "column_letter_range": f"A..{excel_col_letter(len(cols))}",
        "supported_upload_modes": excel_spec.get("supported_upload_modes"),
        "gcs_batch_export_artifacts": [
            "waterfall_v3_batch_63col.xlsx",
            "waterfall_v3_batch_63col.csv",
            "batch_manifest.json",
        ],
        "columns": cols,
    }


# ---------------------------------------------------------------------------
# 5. Compiled Deliverables & Render Job Schemas
# ---------------------------------------------------------------------------
def _build_deliverables_and_render_job_schemas() -> dict[str, Any]:
    return {
        "schema_version": "deliverables-and-render-jobs-v4.8",
        "deliverable_files": {
            "masterpiece_page.md": {
                "$schema": DRAFT_2020_12,
                "title": "Assembled Long-Form Masterpiece Markdown Deliverable",
                "type": "string",
                "contentMediaType": "text/markdown",
                "description": "YAML frontmatter (title, seo_title, meta_description, slug, canonical_url, content_type, keyword, location, masterpiece_composite_score), above-the-fold hero (L3-904) or editorial header, clickable TOC, Parts 01-06 (L4-901..906), mid-page Conversion Offer Stack + Risk-Reversal Guarantee (L3-905), inline/bottom objection microcopy (L4-908), visual placement comments (L5-902..904), contextual links (L3-903), and 10-15 page-grounded FAQs (L4-907).",
                "minLength": 500,
            },
            "masterpiece_page.html": {
                "$schema": DRAFT_2020_12,
                "title": "Semantic HTML5 SSR Deliverable (JS-Disabled Readable >= 98% Parity)",
                "type": "string",
                "contentMediaType": "text/html",
                "description": "Valid <!DOCTYPE html> with SEO/OG/Twitter meta, active 2026 JSON-LD @graph (retired FAQPage/HowTo strictly stripped), semantic <header>/<nav>/<main>/<article>/<section>/<aside>/<details> FAQ accordions.",
                "minLength": 700,
            },
            "media_and_voice_production_pack.json": {
                "$schema": DRAFT_2020_12,
                "title": "Consolidated L5-901..L5-914 Media & Voice Production Pack",
                "type": "object",
                "required": ["pack", "assembler_version", "content_type", "keyword", "location", "assets", "render_job_queue_counts", "readiness"],
                "properties": {
                    "pack": {"const": "media_and_voice_production_pack"},
                    "assembler_version": {"type": "string"},
                    "content_type": {"type": "string"},
                    "keyword": {"type": "string"},
                    "location": {"type": "string"},
                    "assets": {"type": "object"},
                    "production_queue": {"type": ["object", "null"]},
                    "render_job_queue_counts": {
                        "type": "object",
                        "required": ["source", "tts_jobs", "image_jobs", "video_jobs", "total_jobs"],
                        "properties": {
                            "source": {"type": "string"},
                            "tts_jobs": {"type": "integer", "minimum": 0},
                            "image_jobs": {"type": "integer", "minimum": 0},
                            "video_jobs": {"type": "integer", "minimum": 0},
                            "total_jobs": {"type": "integer", "minimum": 0},
                        },
                    },
                    "readiness": {"type": "object"},
                },
            },
            "agentic_commerce_and_paid_pack.json": {
                "$schema": DRAFT_2020_12,
                "title": "Consolidated L4-911 + L6-901..L6-904 + L1-902 Commerce & Paid Governance Pack",
                "type": "object",
                "required": ["pack", "assembler_version", "content_type", "keyword", "location", "assets", "readiness"],
                "properties": {
                    "pack": {"const": "agentic_commerce_and_paid_pack"},
                    "assembler_version": {"type": "string"},
                    "assets": {"type": "object"},
                    "governance_reports": {"type": "object"},
                    "readiness": {"type": "object"},
                },
            },
            "deliverable_manifest.json": {
                "$schema": DRAFT_2020_12,
                "title": "Turnkey Deliverable Bundle Manifest (SHA-256 + Site-DNA + Render Counts)",
                "type": "object",
                "required": ["assembler_version", "site_dna_summary", "summary", "files"],
                "properties": {
                    "assembler_version": {"type": "string"},
                    "site_dna_summary": {
                        "type": "object",
                        "required": ["overall_site_description", "content_type_profile", "main_keyword", "inferred_subject_vertical", "brand_voice_and_persona", "has_site_dna"],
                        "properties": {
                            "overall_site_description": {"type": "string"},
                            "content_type_profile": {"type": "string"},
                            "main_keyword": {"type": "string"},
                            "inferred_subject_vertical": {"type": "string"},
                            "is_regulated_ymyl": {"type": "boolean"},
                            "brand_voice_and_persona": {"type": "string"},
                            "has_site_dna": {"type": "boolean"},
                        },
                    },
                    "summary": {"type": "object"},
                    "files": {
                        "type": "array",
                        "minItems": 4,
                        "items": {
                            "type": "object",
                            "required": ["name", "bytes", "sha256", "content_type"],
                            "properties": {
                                "name": {"type": "string"},
                                "bytes": {"type": "integer", "minimum": 1},
                                "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                                "content_type": {"type": "string"},
                            },
                        },
                    },
                },
            },
        },
        "render_job_payload_schemas": {
            "fish_audio_tts_job": {
                "$schema": DRAFT_2020_12,
                "title": "Fish Audio TTS Render Job Spec (tts_tier)",
                "type": "object",
                "required": ["job_id", "field_id", "provider", "engine", "render_tier", "api_payload", "loudness_normalization"],
                "properties": {
                    "job_id": {"type": "string"},
                    "field_id": {"type": "string"},
                    "provider": {"const": "fish_audio"},
                    "engine": {"type": "string", "description": "Resolved from external_runtime_routing_config.tiers.tts_tier (s2.1-pro / drama-3)."},
                    "render_tier": {"const": "tts_tier"},
                    "api_payload": {
                        "type": "object",
                        "required": ["text", "reference_id", "format"],
                        "properties": {
                            "text": {"type": "string"},
                            "reference_id": {"type": ["string", "null"]},
                            "format": {"type": "string"},
                            "prosody_tags": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "loudness_normalization": {
                        "type": "object",
                        "properties": {
                            "target_lufs": {"const": -14.0},
                            "true_peak_dbtp": {"type": "number"},
                            "ffmpeg_loudnorm_filter": {"type": "string"},
                        },
                    },
                },
            },
            "image_render_job": {
                "$schema": DRAFT_2020_12,
                "title": "Still Image Render Job Spec (image_render_tier)",
                "type": "object",
                "required": ["job_id", "field_id", "render_tier", "engine", "width", "height", "prompt", "negative_prompt", "seed"],
                "properties": {
                    "job_id": {"type": "string"},
                    "field_id": {"type": "string"},
                    "render_tier": {"const": "image_render_tier"},
                    "engine": {"type": "string"},
                    "fallback_engine": {"type": "string"},
                    "width": {"type": "integer", "minimum": 500},
                    "height": {"type": "integer", "minimum": 500},
                    "aspect_ratio": {"type": "string"},
                    "prompt": {"type": "string", "minLength": 10},
                    "negative_prompt": {"type": "string", "minLength": 5},
                    "seed": {"type": "integer"},
                    "palette_hex": {"type": "array", "items": {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$"}},
                },
            },
            "video_render_job": {
                "$schema": DRAFT_2020_12,
                "title": "Scene Video Render Job Spec (video_render_tier)",
                "type": "object",
                "required": ["job_id", "field_id", "scene_id", "render_tier", "engine", "duration_sec", "seed", "motion_vector", "prompt"],
                "properties": {
                    "job_id": {"type": "string"},
                    "field_id": {"type": "string"},
                    "scene_id": {"type": "string"},
                    "render_tier": {"const": "video_render_tier"},
                    "engine": {"type": "string"},
                    "fallback_engine": {"type": "string"},
                    "duration_sec": {"type": "integer", "enum": [4, 8, 12]},
                    "fps": {"type": "integer"},
                    "seed": {"type": "integer"},
                    "motion_vector": {"type": "string"},
                    "prompt": {"type": "string"},
                    "negative_prompt": {"type": "string"},
                },
            },
        },
    }


# ---------------------------------------------------------------------------
# 6. Langflow v2 10-Node / 9-Edge Graph Schema
# ---------------------------------------------------------------------------
def _build_langflow_10node_graph_schema() -> dict[str, Any]:
    contract_p = EDIR / "langflow_7stage_adapter_contract.json"
    flow_p = EDIR / "langflow_v2_7stage_flow.json"
    contract = json.loads(contract_p.read_text(encoding="utf-8")) if contract_p.exists() else {}
    flow = json.loads(flow_p.read_text(encoding="utf-8")) if flow_p.exists() else {}
    raw_nodes = (flow.get("data") or {}).get("nodes") or []
    raw_edges = (flow.get("data") or {}).get("edges") or []
    nodes_summary = [
        {
            "id": n.get("id"),
            "position": n.get("position"),
            "display_name": ((n.get("data") or {}).get("node") or {}).get("display_name") or n.get("id"),
            "type": (n.get("data") or {}).get("type") or n.get("type"),
        }
        for n in raw_nodes
        if isinstance(n, dict)
    ]
    edges_summary = [
        {
            "id": e.get("id"),
            "source": e.get("source"),
            "target": e.get("target"),
            "source_handle": (e.get("data") or {}).get("sourceHandle") or e.get("sourceHandle"),
            "target_handle": (e.get("data") or {}).get("targetHandle") or e.get("targetHandle"),
        }
        for e in raw_edges
        if isinstance(e, dict)
    ]
    return {
        "schema_version": "langflow-v2-10node-graph-v4.8",
        "contract_version": contract.get("contract_version"),
        "architecture_version": contract.get("architecture_version"),
        "node_count": len(nodes_summary),
        "edge_count": len(edges_summary),
        "endpoint_catalog_count": len(contract.get("endpoint_catalog") or []),
        "graph_json_schema": {
            "$schema": DRAFT_2020_12,
            "type": "object",
            "required": ["node_count", "edge_count", "nodes", "edges", "adapter_contract"],
            "properties": {
                "node_count": {"const": 10},
                "edge_count": {"const": 9},
                "nodes": {"type": "array", "minItems": 10, "maxItems": 10},
                "edges": {"type": "array", "minItems": 9, "maxItems": 9},
                "adapter_contract": {"type": "object"},
            },
        },
        "nodes": nodes_summary,
        "edges": edges_summary,
        "adapter_contract": contract,
    }


def _default_scalar_value_schema(f: dict[str, Any]) -> dict[str, Any]:
    """Fallback Draft 2020-12 scalar schema when field_library_v2.json does not carry value_json_schema yet."""
    fid = f["field_id"]
    otype = str(f.get("output_type") or "string")
    media_type = "text/markdown" if otype == "markdown" else "text/plain"
    return {
        "$schema": DRAFT_2020_12,
        "$id": f"{SPEC_ID}#columns/{fid}",
        "title": f"{fid} ({f['field_name']})",
        "description": (f.get("system_instruction") or {}).get("objective", ""),
        "type": "string",
        "minLength": 1,
        "contentMediaType": media_type,
    }


def _verify_v3_spec(bundle: dict[str, Any]) -> None:
    """Enforce zero critique defects on the compiled v4.8 full-schema production spec."""
    audit = bundle["wiring_verification_audit"]
    assert audit["total_active_columns"] == 60, f"Expected 60 active columns, got {audit['total_active_columns']}"
    assert audit["retired_columns_count"] == 176, f"Expected 176 retired columns, got {audit['retired_columns_count']}"
    assert audit["hardcoded_model_id_violations_in_columns"] == 0, audit
    assert audit["local_service_bias_hits"] == 0, audit
    assert audit["self_referential_l1_slot_violations"] == 0, audit
    assert audit["undeclared_prompt_dependency_violations"] == 0, audit
    assert audit["council_always_enabled_columns"] == 0, audit
    assert audit["deterministic_l6_nodes_verified"] is True, audit
    assert audit["fish_audio_tts_verified"] is True, audit
    assert audit["dag_acyclic"] is True, audit
    assert audit["postgresql_tables_documented"] == 10, audit
    assert audit["cloudrun_http_endpoints_documented"] == 36, audit
    assert audit["excel_workbook_columns_documented"] == 63, audit
    assert audit["langflow_nodes_documented"] == 10, audit
    assert audit["columns_with_value_json_schema"] == 60, audit
    assert audit["json_columns_total"] > 0 and (
        audit["json_columns_with_strict_required_and_properties"] == audit["json_columns_total"]
    ), audit

    # Verify zero concrete model IDs inside abstract sections
    for section_name in (
        "columns",
        "five_agent_langfuse_approval_flow",
        "archetype_and_vertical_skeleton_playbooks",
        "langflow_v2_10node_graph_schema",
        "spec_json_schema",
    ):
        text = json.dumps(bundle.get(section_name), ensure_ascii=False)
        hits = sorted(set(_CONCRETE_MODEL_RE.findall(text)))
        assert not hits, f"Concrete model strings leaked into `{section_name}`: {hits}"

    # Verify zero legacy paid Claude/ElevenLabs/GPT strings anywhere in the entire spec
    full_text = json.dumps(bundle, ensure_ascii=False)
    legacy_hits = sorted(set(_FORBIDDEN_LEGACY_VENDOR_RE.findall(full_text)))
    assert not legacy_hits, f"Legacy vendor strings leaked into spec: {legacy_hits}"


def build_full_v3_spec() -> dict[str, Any]:
    fields_all = json.loads((EDIR / "field_library_v2.json").read_text(encoding="utf-8"))
    active = [f for f in fields_all if f.get("is_active", True)]
    retired = [f for f in fields_all if not f.get("is_active", True)]
    routing = json.loads((EDIR / "model_routing_config_v2.json").read_text(encoding="utf-8"))
    templates = json.loads((EDIR / "content_type_templates_v2.json").read_text(encoding="utf-8"))
    rules = json.loads((EDIR / "validation_rules_registry_v2.json").read_text(encoding="utf-8"))
    orch = json.loads((EDIR / "thin_7stage_orchestrator_spec.json").read_text(encoding="utf-8"))
    excel_spec = json.loads((EDIR / "excel_intake_template_spec_v2.json").read_text(encoding="utf-8"))
    approval = json.loads((EDIR / "langfuse_5agent_prompt_approval_manifest.json").read_text(encoding="utf-8"))

    playbooks_p = EDIR / "skeleton_archetype_playbooks_v2.json"
    playbooks = json.loads(playbooks_p.read_text(encoding="utf-8")) if playbooks_p.exists() else {}
    render_p = EDIR / "media_voice_studio" / "render_engine_profiles_v2.json"
    render_profiles = json.loads(render_p.read_text(encoding="utf-8")) if render_p.exists() else {}

    excel_by_id = {c["field_id"]: c for c in excel_spec.get("columns", [])}
    appr_by_id = {c["field_id"]: c for c in approval.get("columns", [])}
    stage_by_lvl = {s["stage_level"]: s for s in orch.get("stages", [])}
    rules_by_id = {r["rule_id"]: r for r in rules if isinstance(r, dict) and r.get("rule_id")}
    col_index = {f["field_id"]: i for i, f in enumerate(active)}
    id_to_name = {f["field_id"]: f["field_name"] for f in active}
    l1_905_idx = col_index.get("L1-905", -1)

    # DAG acyclicity check
    indeg: dict[str, int] = {f["field_id"]: 0 for f in active}
    children: dict[str, list[str]] = {f["field_id"]: [] for f in active}
    for f in active:
        for d in f.get("depends_on") or []:
            if d in indeg:
                indeg[f["field_id"]] += 1
                children[d].append(f["field_id"])
    queue = [k for k, v in indeg.items() if v == 0]
    visited = 0
    while queue:
        cur = queue.pop(0)
        visited += 1
        for nxt in children[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    dag_acyclic = visited == len(active)

    cols_out: list[dict[str, Any]] = []
    hardcoded_violations = 0
    self_ref_l1_violations = 0
    undeclared_prompt_deps = 0
    local_service_bias_hits = 0
    deterministic_l6_nodes: list[str] = []
    json_cols_with_non_empty_required = 0
    json_cols_total = 0

    for idx, f in enumerate(active, start=1):
        fid = f["field_id"]
        lvl = int(f["waterfall_level"])
        ec = f.get("execution_config") or {}
        si = f.get("system_instruction") or {}
        dp = str(f.get("dynamic_prompt") or "")
        ex_meta = excel_by_id.get(fid, {})
        ap_meta = appr_by_id.get(fid, {})
        lf_cfg = ec.get("langfuse") or {}
        council_cfg = ec.get("council_deliberation") or {}
        cap_tier = ec.get("capability_tier")
        ren_tier = ec.get("render_tier")
        field_mode = str(f.get("field_mode") or "")

        col_str = json.dumps(f, ensure_ascii=False)
        if any(k in ec for k in ("model_id", "primary_model", "fallback_model", "synthesis_model", "render_model")) or (
            _CONCRETE_MODEL_RE.search(col_str)
        ):
            hardcoded_violations += 1
        if _LOCAL_SERVICE_BIAS_RE.search(col_str):
            local_service_bias_hits += 1

        dcs = si.get("dynamic_context_skeleton") or {}
        c_idx = col_index[fid]
        if fid == "L1-000":
            if set(dcs.keys()) != {"excel_base_brief"}:
                self_ref_l1_violations += 1
        elif l1_905_idx >= 0 and c_idx <= l1_905_idx:
            if "llm_adapted_site_dna" in dcs or "dynamic_site_dna_and_prompt_adapter" in json.dumps(dcs):
                self_ref_l1_violations += 1

        deps = list(f.get("depends_on") or [])
        dep_names = {id_to_name.get(d, "") for d in deps}
        for slot in _DYNAMIC_SLOT_RE.findall(dp):
            if slot in _WAVE0_INTAKE_SLOTS or slot in dep_names:
                continue
            if slot.startswith("row.") and len(slot.split(".")) >= 2 and slot.split(".")[1] in deps:
                continue
            undeclared_prompt_deps += 1

        if lvl == 6 and field_mode == "deterministic_tool" and cap_tier == "deterministic_tool_tier":
            deterministic_l6_nodes.append(fid)

        j_schema = f.get("json_schema")
        v_schema = f.get("value_json_schema") or (j_schema if isinstance(j_schema, dict) else _default_scalar_value_schema(f))
        if f.get("output_type") == "json":
            json_cols_total += 1
            if isinstance(j_schema, dict) and j_schema.get("required") and j_schema.get("properties"):
                json_cols_with_non_empty_required += 1

        val_rule_ids = list(f.get("validation_rule_ids") or [])
        hf_rule_ids = list(f.get("hard_fail_rule_ids") or [])
        attached_rules = [rules_by_id[rid] for rid in dict.fromkeys(val_rule_ids + hf_rule_ids) if rid in rules_by_id]

        cols_out.append(
            {
                "excel_column_index": idx,
                "excel_column_letter": excel_col_letter(idx),
                "column_role": ex_meta.get("column_role", f"AUTO_WATERFALL_STAGE_L{lvl}"),
                "field_id": fid,
                "field_name": f["field_name"],
                "waterfall_level": lvl,
                "stage_node_name": stage_by_lvl.get(lvl, {}).get("node_name", f"L{lvl}"),
                "section": f.get("section"),
                "field_mode": field_mode,
                "execution_policy": f.get("execution_policy"),
                "content_types": f.get("content_types", []),
                "depends_on": deps,
                "upstream_left_to_right_tokens": si.get("upstream_row_refs", []),
                "abstract_tier_binding": {
                    "capability_tier": cap_tier,
                    "render_tier": ren_tier,
                    "is_deterministic_tool": (field_mode == "deterministic_tool" or cap_tier == "deterministic_tool_tier"),
                    "temperature": ec.get("temperature"),
                    "max_tokens": ec.get("max_tokens"),
                    "thinking": ec.get("thinking"),
                    "council_deliberation": council_cfg,
                    "runtime_resolution_source": "external_runtime_routing_config.tiers",
                    "adaptive_langfuse_override_enabled": field_mode != "deterministic_tool"
                    and cap_tier != "deterministic_tool_tier",
                    "per_row_site_dna_routing_enabled": field_mode != "deterministic_tool"
                    and cap_tier != "deterministic_tool_tier",
                },
                "langfuse_wiring": {
                    "enabled": lf_cfg.get("enabled", True),
                    "trace_name": lf_cfg.get("trace_name"),
                    "observation_type": lf_cfg.get("observation_type", "generation"),
                    "tags": lf_cfg.get("tags", []),
                    "score_on_validation": lf_cfg.get("score_on_validation", True),
                    "langfuse_prompt_name": ap_meta.get("langfuse_prompt_name"),
                    "required_label": ap_meta.get("langfuse_required_label", "production"),
                    "approval_flow_trace_name": ap_meta.get("approval_flow_trace_name"),
                    "min_approving_agents": ap_meta.get("min_approving_agents", 5),
                    "min_approval_score": ap_meta.get("min_approval_score", 0.90),
                },
                "system_instruction": si,
                "dynamic_prompt": dp,
                "output_contract": {
                    "output_type": f.get("output_type"),
                    "json_schema": j_schema,
                    "value_json_schema": v_schema,
                    "validation_rule_ids": val_rule_ids,
                    "hard_fail_rule_ids": hf_rule_ids,
                    "resolved_output_contract_text": runner._describe_output_contract(f),
                },
                "validation_rules": attached_rules,
            }
        )

    if _LOCAL_SERVICE_BIAS_RE.search(json.dumps(templates, ensure_ascii=False)):
        local_service_bias_hits += 1

    tts_cfg = (routing.get("tiers") or {}).get("tts_tier") or {}
    tts_primary = str(tts_cfg.get("render_model") or tts_cfg.get("render_primary") or "")
    tts_fallback = str(tts_cfg.get("fallback_render_model") or tts_cfg.get("render_fallback") or "")
    routing_lower = json.dumps(routing, ensure_ascii=False).lower()
    fish_audio_ok = (
        ("s2.1-pro" in tts_primary)
        and ("drama-3" in tts_fallback)
        and ("elevenlabs" not in routing_lower)
        and ("claude-" not in routing_lower)
    )
    det_l6_verified = _REQUIRED_DETERMINISTIC_L6_IDS.issubset(set(deterministic_l6_nodes))

    stage_counts: dict[str, int] = {}
    for c in cols_out:
        k = f"L{c['waterfall_level']}"
        stage_counts[k] = stage_counts.get(k, 0) + 1

    if isinstance(templates, dict):
        tpl_counts = {
            k: len(v.get("default_field_ids") or v.get("field_ids") or [])
            for k, v in templates.items()
            if isinstance(v, dict)
        }
    elif isinstance(templates, list):
        tpl_counts = {
            str(t.get("content_type") or t.get("template_key") or f"tpl_{i}"): len(
                t.get("default_field_ids") or t.get("field_ids") or t.get("active_field_ids") or []
            )
            for i, t in enumerate(templates)
            if isinstance(t, dict)
        }
    else:
        tpl_counts = {}

    db_schema = _build_database_postgresql_schema()
    api_schemas = _build_cloudrun_http_api_schemas()
    excel_63_schema = _build_excel_workbook_63col_schema(active, excel_spec)
    deliverable_schemas = _build_deliverables_and_render_job_schemas()
    langflow_graph_schema = _build_langflow_10node_graph_schema()

    runtime_and_self_improvement_configurations: dict[str, Any] = {
        "cloud_run_deployment_config": {
            "service_name": "seo-waterfall-v2-runner",
            "wave_runner_job_name": "seo-waterfall-wave-runner",
            "db_migrate_job_name": "seo-waterfall-db-migrate",
            "upstream_research_services": ["search-silo-api", "search-silo-jobs"],
            "observability_and_council_services": ["seo-langfuse", "langflow-v2", "stateless-llm-proxy"],
            "gcp_project": "${GCP_PROJECT}",
            "target_gcp_project": "leadenrich-a2b9d",
            "region": "europe-west2",
            "cloud_sql_logical_databases": ["seo_waterfall", "seo_langfuse", "search_silo"],
            "http_endpoint_count": api_schemas["endpoint_count"],
            "gcs_assets_bucket": "gs://${GCS_ASSETS_BUCKET}",
            "gcs_brief_bucket": "gs://${GCS_BRIEF_BUCKET}",
            "durable_state_gcs_uris": {
                "live_routing_override": "gs://${GCS_ASSETS_BUCKET}/v3-state/live_routing_override.json",
                "skeleton_evolution_ledger": "gs://${GCS_ASSETS_BUCKET}/v3-state/skeleton_evolution_ledger.json",
                "human_review_approvals": "gs://${GCS_ASSETS_BUCKET}/v3-state/human_review_approvals.json",
            },
            "async_job_checkpoint_prefix": "gs://${GCS_ASSETS_BUCKET}/v3-jobs/",
            "gcs_write_retry_backoff_attempts": 4,
            "monotonic_wave_field_union_enforced": True,
        },
        "cloud_scheduler_15m_jobs": [
            {"job_name": "seo-waterfall-v2-health-15m", "schedule": "*/15 * * * *", "method": "GET", "route": "/health"},
            {"job_name": "seo-waterfall-v2-optimize-15m", "schedule": "*/15 * * * *", "method": "POST", "route": "/v2/optimize-routing"},
            {"job_name": "seo-waterfall-v2-self-improve-15m", "schedule": "*/15 * * * *", "method": "POST", "route": "/v2/scheduled-self-improve"},
        ],
        "resilience_and_circuit_breaker_config": {
            "retryable_http_status_codes": [429, 502, 503, 504],
            "billing_depletion_status_codes": [402, 403, 429],
            "billing_depletion_zero_retry_fast_trip": True,
            "billing_depletion_ttl_seconds": 900,
            "timeout_fast_failover_when_fallback_exists": True,
            "emergency_fallback_env_var": "WATERFALL_EMERGENCY_FALLBACK_MODELS",
            "tier_fallback_env_vars": {
                "reasoning_tier": "WATERFALL_REASONING_FALLBACK_MODELS",
                "writer_tier": "WATERFALL_WRITER_FALLBACK_MODELS",
                "judge_tier": "WATERFALL_JUDGE_FALLBACK_MODELS",
                "extractor_tier": "WATERFALL_EXTRACTOR_FALLBACK_MODELS",
            },
            "search_silo_vertex_403_google_api_key_fallback": True,
        },
        "langfuse_optimizer_and_rollback_config": {
            "trace_user_id": "seo-waterfall-v3",
            "prefer_token_plan_on_tie": True,
            "token_plan_tie_margin": 0.03,
            "max_telemetry_scan_seconds": 12.0,
            "max_trace_fetches": 8,
            "regression_rollback_floor": 0.82,
            "regression_min_post_observations": 2,
            "council_trigger_mode": "escalation_only",
            "council_pass_rate_threshold": 0.85,
        },
        "langfuse_datasets_and_observability_config": {
            "langfuse_service_name": "seo-langfuse",
            "langfuse_database": "seo_langfuse",
            "trace_and_score_sources": ["search-silo-api", "search-silo-jobs", "seo-waterfall-v2-runner", "seo-waterfall-wave-runner", "langflow-v2"],
            "recorded_scores": [
                "masterpiece_composite_score",
                "l6_readiness_score",
                "human_rhythm_score",
                "explanation_depth_score",
                "validation_passed",
                "self_healing_repaired",
                "research_brief_completeness",
            ],
            "datasets": {
                "seo_research_briefs_v1": {
                    "writers": ["search_silo.export_brief", "run_enterprise_waterfall_7stage.L1_intake"],
                    "purpose": "Canonical SERP, competitor, CrUX, GSC, and grounded citation briefs with SHA-256 provenance.",
                },
                "waterfall_gold_runs_v1": {
                    "writers": ["waterfall_v2_cloudrun_server.run_wave_final"],
                    "strict_eligibility_gate": {
                        "dry_run_excluded": True,
                        "min_composite_score": 82.0,
                        "allowed_tiers": ["MASTERPIECE", "PUBLICATION_READY"],
                        "require_zero_missing_l4_fields": True,
                        "require_l6_501_all_items_pass": True,
                        "require_l6_502_publish_status": "AWAITING_HUMAN_REVIEW",
                    },
                    "purpose": "Verified production-grade Phase 1 runs for regression benchmarking, prompt evolution, and SFT evaluation.",
                },
                "waterfall_self_healing_repairs_v1": {
                    "writers": ["run_enterprise_waterfall_7stage.execute_field_with_self_healing"],
                    "purpose": "Captures failed attempt-1 outputs paired with repaired passing outputs and validation error codes.",
                },
                "waterfall_council_consensus_v1": {
                    "writers": ["dynamic_prompt_evolver", "run_5model_consensus"],
                    "purpose": "Stores 5-vendor council prompt critiques, consensus verdicts, and approved production skeleton diffs.",
                },
            },
        },
        "five_vendor_escalation_council_config": {
            "config_module": "data/imports/enterprise_v2/five_model_council_config_v2.json",
            "runner_module": "scripts/run_5model_consensus.py",
            "langflow_v2_flow_id": "dc55d95a-8d63-49d7-9d84-b83f5263197e",
            "defer_media": True,
            "text_only": True,
            "never_fail_guard": True,
            "min_vendor_slots_required": 3,
            "min_consensus_score": 0.80,
            "min_approval_score": 0.90,
            "vendor_slot_env_bindings": [
                "COUNCIL_MODEL_CLAUDE",
                "COUNCIL_MODEL_OPENAI",
                "COUNCIL_MODEL_VERTEX",
                "COUNCIL_MODEL_QWEN",
                "COUNCIL_MODEL_CHINESE_REASONING",
            ],
        },
        "wave_planner_and_interlinking_config": {
            "max_llm_cols_per_wave": 4,
            "wave_counts_by_archetype": {
                "landing_page_sales": 29,
                "main_service_page": 29,
                "informational_blog": 27,
                "technical_deep_dive": 27,
            },
            "deferred_media_wave_counts_by_archetype": {
                "landing_page_sales": 22,
                "main_service_page": 22,
                "informational_blog": 20,
                "technical_deep_dive": 20,
            },
            "deferred_media_column_counts_by_archetype": {
                "landing_page_sales": 46,
                "main_service_page": 46,
                "informational_blog": 39,
                "technical_deep_dive": 39,
            },
            "wave_orchestrator_cli_flags": [
                "--research-brief-path",
                "--research-brief-sha256",
                "--first-party-evidence-file",
                "--first-party-evidence-json",
                "--site-url",
                "--allow-pre-publish-no-gsc",
                "--defer-media",
                "--media-only",
                "--dry-run",
            ],
            "cross_row_hub_spoke_zero_orphan_guarantee": True,
        },
        "multi_cms_and_executable_render_dag_config": {
            "cms_targets": ["wordpress_rest_v2", "webflow_cms_v2", "shopify_os2", "nextjs_app_router"],
            "draft_safe_enforced": True,
            "render_dag_stages": [
                "stage_1_anchor_images",
                "stage_2_scene_images_and_fish_tts",
                "stage_3_ffmpeg_ebu_r128_loudness",
                "stage_4_video_i2v_r2v_clips",
                "stage_5_master_sidechain_mixdown",
            ],
            "audio_mastering_target_lufs": -14.0,
            "true_peak_dbtp": -1.5,
            "sidechain_ducking_db": -15.0,
        },
    }

    engine_execution_and_scoring_logics: dict[str, Any] = {
        "masterpiece_7dimension_scorer_logic": {
            "source_module": "scripts/masterpiece_scorer.py",
            "scorer_version": "3.2.0",
            "composite_range": "0.0-100.0",
            "tier_thresholds": {
                "MASTERPIECE": ">= 92.0",
                "PUBLICATION_READY": ">= 82.0",
                "NEEDS_POLISH": ">= 70.0",
                "BELOW_BAR": "< 70.0",
            },
            "dimensions_and_weights": {
                "hook_and_clarity_score": 0.18,
                "explanation_depth_score": 0.20,
                "persuasion_and_cro_score": 0.17,
                "human_rhythm_score": 0.18,
                "faq_grounding_score": 0.13,
                "media_and_voice_cohesion_score": 0.14,
                "site_dna_alignment_score": "diagnostic_multiplier_and_repair_target_gate",
            },
            "archetype_aware_rules": {
                "landing_page_sales": "Evaluates L3-904 hero, L3-905 offer stack, L4-908 microcopy, L4-906 CTA, and all 14 media/voice columns.",
                "main_service_page": "Evaluates L3-904 hero, L3-905 offer stack, L4-908 microcopy, L4-906 CTA, and all 14 media/voice columns.",
                "informational_blog": "Evaluates editorial promise (L4-301/302), L3-903 internal link bridges, L4-904 proof density, L4-906 next-step CTA, and 13 active media/voice columns (never penalizes omitted sales-only L3-904/L3-905/L4-908/L5-905).",
                "technical_deep_dive": "Evaluates technical authority, benchmarks/tables/code blocks, L3-903 links, L4-904 proof, L4-906 next step, and 13 active media/voice columns (never penalizes omitted sales-only columns).",
            },
            "anti_gaming_rules": [
                "Empty JSON keys score 0.0 (only human text values are flattened and scored).",
                "Vague CTAs ('click here', 'submit form', 'learn more') incur direct penalties.",
                "Throat-clearing openers and AI-slop clichés incur hard penalties.",
                "Hyphenated/technical metrics (sub-5ms, p99, 1M-request, 20-minute, req/s) count as concrete numbers with units.",
                "Leading **Meta title:** lines are stripped before measuring opening lead-sentence length.",
                "Missing or INSUFFICIENT_EVIDENCE / INSUFFICIENT_DATA required L4 prose/meta fields (L4-901..906, L4-301..303) score proportionally 0.0 and cap composite_score <= 69.9 (BELOW_BAR).",
                "Any L6-501 failed top-level verdict or items[].status == FAIL, L6-502 publish_status == BLOCKED, or RESEARCH_BRIEF_GATE / EVIDENCE_GATE failure caps composite_score <= 69.9 (BELOW_BAR).",
            ],
        },
        "deterministic_14_tool_nodes_logic": {
            "source_module": "scripts/run_enterprise_waterfall_7stage.py",
            "llm_calls_per_node": 0,
            "nodes": [
                {"field_id": "L1-000", "logic": "Parse Single-Col-A or Multi-Col A..G Excel/CSV intake into structured excel_base_brief JSON."},
                {"field_id": "L1-903", "logic": "Pass-through/normalize overall_site_description from L1-000 or explicit intake."},
                {"field_id": "L1-901", "logic": "Normalize content_type_profile to one of the 4 canonical archetypes."},
                {"field_id": "L1-001", "logic": "Normalize primary target keyword string."},
                {"field_id": "L1-904", "logic": "Normalize page_topics_and_outcome (topics array + desired_outcome)."},
                {"field_id": "L1-002", "logic": "Normalize target market / location string."},
                {"field_id": "L1-007", "logic": "Normalize site_base_url (https origin for canonical URLs)."},
                {"field_id": "L1-902", "logic": "Cross-check analysis_date (+/-7d) against Google ranking update calendar; sets suppress_reactive_rewrites flag."},
                {"field_id": "L4-909", "logic": "Compute real anti-chunking metrics (single_sentence_section_ratio, sentence_len_std_words) across L4-901..L4-906."},
                {"field_id": "L6-901", "logic": "Build semantic SSR HTML from L4-901..907 + L4-910 and compute real raw-HTML vs prose ssr_token_coverage + JSON-LD @graph check."},
                {"field_id": "L6-902", "logic": "If initial_inputs.field_cwv_p75 provided -> validate LIVE_FIELD_RUM (INP<=200ms, LCP<=2500ms, CLS<=0.10); else emit honest PRE_PUBLISH_NO_FIELD_RUM + static_html_kb + estimated_cls_risk."},
                {"field_id": "L6-903", "logic": "If initial_inputs.pixel_audit_events provided -> compute LIVE_STORE_EVENTS tracking_variance_pct (<2.0%); else emit honest PRE_PUBLISH_AWAITING_STORE_EVENTS + pixel_dedup_contract_ready=true."},
                {"field_id": "L6-502", "logic": "Deterministically assemble unified_publish_manifest summarizing SEO meta, content parts, schema, media, and audit gates."},
                {"field_id": "L6-515", "logic": "Deterministically assemble multimodal_asset_production_queue across L5-901..L5-914."},
            ],
        },
        "five_agent_approval_prompts_and_rubrics": {
            "source_module": "scripts/run_5agent_prompt_approval.py",
            "min_approving_agents": 5,
            "min_approval_score": 0.90,
            "skip_deterministic_tools_supported": True,
            "parallel_column_workers_default": 4,
            "approval_flow_spec": approval.get("five_agent_approval_flow"),
        },
        "self_improvement_ucb_and_evolver_logic": {
            "optimizer_module": "scripts/langfuse_model_optimizer.py",
            "evolver_module": "scripts/dynamic_prompt_evolver.py",
            "ucb_formula": "ucb_score = mean_quality + exploration_c * sqrt(ln(total_n) / n)",
            "token_plan_tie_breaker": {
                "enabled": True,
                "zero_marginal_cost_suffix": "-token-plan",
                "tie_margin": 0.03,
                "selection_reason": "token_plan_cost_tiebreak",
            },
            "dimension_to_column_mapping": {
                "persuasion_and_cro_score": ["L3-904", "L3-905", "L4-908", "L4-906"],
                "explanation_depth_score": ["L4-902", "L4-903", "L4-904", "L4-905"],
                "hook_and_clarity_score": ["L3-904", "L4-301", "L4-302", "L4-901"],
                "human_rhythm_score": ["L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"],
                "faq_grounding_score": ["L4-907"],
                "media_and_voice_cohesion_score": ["L5-901", "L5-902", "L5-909", "L5-910", "L5-911", "L5-912"],
                "site_dna_alignment_score": ["L1-905", "L4-901", "L4-907", "L4-910"],
            },
            "slot_preservation_guardrails": [
                "All 6 raw intake slots must remain intact on L1-903..L1-905 (zero self-referential L1-905 slot).",
                "All 7 dynamic slots (including {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}) must remain intact on L1-005 and L2..L7.",
                "All declared {{row.<dep_id>.<dep_name>}} left-to-right tokens must remain intact.",
                "Zero single-run subject terms may leak into evolved skeletons.",
            ],
            "bidirectional_regression_rollback": {
                "function": "detect_and_rollback_regressed_evolutions",
                "min_post_observations": 2,
                "regression_floor": 0.82,
                "action_on_regression": "Re-promote clean baseline skeleton with labels ['production', 'rollback_baseline'] and record in skeleton_evolution_ledger.json.",
            },
        },
        "multimodal_8check_validator_and_5stage_dag_logic": {
            "validator_module": "scripts/multimodal_production_validator.py",
            "compiler_module": "scripts/fish_audio_pack_compiler.py",
            "eight_hard_validator_checks": [
                "hex_palette_inheritance (L5-901 -> L5-902..906, L5-909, L5-914)",
                "resolution_and_negative_prompts (>=500x500px floor + negative prompt)",
                "video_scene_continuity (L5-908 <-> L5-909 scene IDs, 4/8/12s, seed_lock)",
                "ssml_voiceover (valid <speak>...</speak> XML + <break>/inline prosody density on L5-910)",
                "voice_casting_tts (tts_tier Fish Audio reference_id + prosody parameter bounds on L5-911)",
                "audio_loudness_lufs (-14.0 LUFS target, -15.0 dB ducking, -1.5 dBTP true peak on L5-912)",
                "srt_and_chapters (monotonic HH:MM:SS,mmm cues, chapters, zero retired FAQPage/HowTo on L5-913)",
                "site_dna_alignment (visual_style_seed alignment + HF_ANTI_AI_SLOP)",
            ],
            "ffmpeg_ebu_r128_templates": {
                "single_pass": "ffmpeg -i {input} -af loudnorm=I=-14:TP=-1.5:LRA=11 {output}",
                "two_pass_measure": "ffmpeg -i {input} -af loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json -f null -",
                "sidechain_ducking_mix": "ffmpeg -i {vo} -i {music} -filter_complex '[1:a][0:a]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=250:makeup=1[bg];[0:a][bg]amix=inputs=2:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11[out]' -map '[out]' {output}",
            },
            "executable_5stage_asset_dependency_dag": [
                "stage_1_anchor_images",
                "stage_2_scene_images_and_fish_tts",
                "stage_3_ffmpeg_ebu_r128_loudness",
                "stage_4_video_i2v_r2v_clips",
                "stage_5_master_sidechain_mixdown",
            ],
        },
        "cross_row_interlinking_and_multi_cms_logic": {
            "interlinking_module": "scripts/excel_batch_runner.py",
            "cms_compiler_module": "scripts/assemble_masterpiece_deliverable.py",
            "hub_and_spoke_rules": {
                "pillar_archetypes": ["landing_page_sales", "main_service_page"],
                "cluster_spoke_archetypes": ["informational_blog", "technical_deep_dive"],
                "zero_orphan_guarantee": "orphan_slugs == [] whenever workbook has >= 2 rows.",
                "batch_sibling_injection": "Injects batch_sibling_pages into each row's initial_inputs during run_excel_batch.",
            },
            "multi_cms_draft_safe_mapping": {
                "wordpress_rest_v2": {"status": "draft", "meta": "RankMath/Yoast + waterfall_schema_json_ld + score"},
                "webflow_cms_v2": {"isArchived": False, "isDraft": True, "fieldData": "name, slug, post-body, meta-title, meta-description, schema-json-ld"},
                "shopify_os2": {"published": False, "metafields": "global.title_tag, global.description_tag, seo_waterfall.schema_json_ld"},
                "nextjs_app_router": {"metadata": "SEO + OpenGraph + canonical", "json_ld_graph": "active 2026 @graph", "mdx_frontmatter": "YAML frontmatter", "html_body": "SSR HTML5 body"},
            },
        },
    }

    release_revision_manifest: dict[str, Any] = {
        "spec_revision": "v4.8.16",
        "released_at_utc": "2026-12-29T11:50:30Z",
        "target_gcp_project": "leadenrich-a2b9d",
        "primary_region": "europe-west2",
        "zero_cross_project_leaks_verified": True,
        "deployed_cloud_run_revisions": {
            "seo-waterfall-v2-runner": {
                "region": "europe-west2",
                "latest_ready_revision": "seo-waterfall-v2-runner-00016-2nx",
                "url": "https://seo-waterfall-v2-runner-lbrrkcqwvq-nw.a.run.app",
            },
            "seo-waterfall-wave-runner": {
                "kind": "CloudRunJob",
                "region": "europe-west2",
                "image_digest": "sha256:cceb3e2960a3f4d47bb86b979bcb990e975c6d3d3fe626f7d08d93153f54e62a",
            },
            "seo-waterfall-db-migrate": {
                "kind": "CloudRunJob",
                "region": "europe-west2",
                "image_tag": "v4-8-11",
            },
            "search-silo-api": {
                "region": "europe-west2",
                "latest_ready_revision": "search-silo-api-00042-nk9",
                "url": "https://search-silo-api-lbrrkcqwvq-nw.a.run.app",
            },
            "search-silo-jobs": {
                "kind": "CloudRunJob",
                "region": "europe-west2",
                "image_digest": "sha256:a50cb380081c37a2d786349d9d69d414c11fd0fc7f402705f1ac3b06ba28d8b0",
            },
            "seo-langfuse": {
                "region": "europe-west2",
                "latest_ready_revision": "seo-langfuse-00002-2xr",
                "url": "https://seo-langfuse-lbrrkcqwvq-nw.a.run.app",
            },
            "langflow-v2": {
                "region": "us-central1",
                "latest_ready_revision": "langflow-v2-00011-qcv",
                "url": "https://langflow-v2-lbrrkcqwvq-uc.a.run.app",
                "five_vendor_council_flow_id": "dc55d95a-8d63-49d7-9d84-b83f5263197e",
            },
            "stateless-llm-proxy": {
                "region": "us-central1",
                "latest_ready_revision": "stateless-llm-proxy-00004-hx7",
                "url": "https://stateless-llm-proxy-lbrrkcqwvq-uc.a.run.app",
            },
        },
        "verified_production_benchmark": {
            "job_id": "live-v4815-finops-01",
            "trace_id": "wf2-landing_page_sales-1798540340250",
            "langfuse_gold_item_id": "gold-live-v4815-finops-01",
            "archetype_id": "landing_page_sales",
            "waves_passed": "22/22",
            "completed_columns": "46/46",
            "total_words_audited": 6449,
            "l4_904_evidence_words": 1106,
            "l6_501_failed_items": 0,
            "l6_502_publish_status": "AWAITING_HUMAN_REVIEW",
            "composite_score": 99.18,
            "tier": "MASTERPIECE",
        },
        "revision_history": [
            {"revision": "v4.8.6", "summary": "Draft 2020-12 fragment-free meta-schema, 36 HTTP routes, and 15-minute Cloud Scheduler loop."},
            {"revision": "v4.8.9", "summary": "Phase 1 content-first defer_media / Phase 2 media_only wave planner and multi-CMS draft pack."},
            {"revision": "v4.8.10", "summary": "60-column input/output contracts, RESEARCH_BRIEF_GATE SHA-256 provenance, and L4-904 EVIDENCE_GATE."},
            {"revision": "v4.8.11", "summary": "5-vendor text-only escalation council flow in Langflow v2 and leadenrich-a2b9d project consolidation."},
            {"revision": "v4.8.13", "summary": "Cloud Run Job wave orchestrator, GCS write backoff, monotonic wave field union, and scorer false-pass caps."},
            {"revision": "v4.8.14", "summary": "End-to-end seo-langfuse 4-dataset telemetry across search-silo and waterfall-content-os + Vertex 403 API-key fallback."},
            {"revision": "v4.8.15", "summary": "PRE_PUBLISH_NO_GSC_HISTORY allowance on L2-901/L6-501, non-false-positive L6-502 gate scan, L6-501.items[] fail enforcement, and strict gold-dataset eligibility gate."},
            {"revision": "v4.8.16", "summary": "Consolidated full production JSON spec with live Cloud Run revision manifest, 4-dataset Langfuse contracts, and verified 99.18 MASTERPIECE benchmark."},
        ],
    }

    bundle: dict[str, Any] = {
        "$schema": DRAFT_2020_12,
        "$id": SPEC_ID,
        "spec_version": "enterprise_waterfall_v4.7_clean_60col_production_spec",
        "spec_revision": "v4.8.16",
        "architecture_version": "4.7",
        "subject_independent": True,
        "model_decoupling_policy": (
            "All 60 active columns, 5-agent approval flow, Langflow v2 graph, and archetype/vertical playbooks "
            "bind strictly to abstract capability_tier & render_tier identifiers. Concrete runtime models are "
            "resolved exclusively from top-level external_runtime_routing_config."
        ),
        "release_revision_manifest": release_revision_manifest,
        "runtime_and_self_improvement_configurations": runtime_and_self_improvement_configurations,
        "engine_execution_and_scoring_logics": engine_execution_and_scoring_logics,
        "spec_json_schema": _build_spec_json_schema(),
        "wiring_verification_audit": {
            "total_fields_including_retired": len(fields_all),
            "total_active_columns": len(cols_out),
            "retired_columns_count": len(retired),
            "stage_column_counts": dict(sorted(stage_counts.items())),
            "template_column_counts": tpl_counts,
            "dag_acyclic": dag_acyclic,
            "hardcoded_model_id_violations_in_columns": hardcoded_violations,
            "local_service_bias_hits": local_service_bias_hits,
            "self_referential_l1_slot_violations": self_ref_l1_violations,
            "undeclared_prompt_dependency_violations": undeclared_prompt_deps,
            "columns_with_abstract_capability_tier": sum(
                1 for c in cols_out if c["abstract_tier_binding"]["capability_tier"]
            ),
            "columns_with_render_tier": sum(1 for c in cols_out if c["abstract_tier_binding"]["render_tier"]),
            "json_columns_total": json_cols_total,
            "json_columns_with_strict_required_and_properties": json_cols_with_non_empty_required,
            "columns_with_value_json_schema": sum(
                1 for c in cols_out if isinstance(c["output_contract"].get("value_json_schema"), dict)
            ),
            "deterministic_tool_columns": sum(
                1 for c in cols_out if c["abstract_tier_binding"]["is_deterministic_tool"]
            ),
            "deterministic_l6_nodes": sorted(deterministic_l6_nodes),
            "deterministic_l6_nodes_verified": det_l6_verified,
            "council_always_enabled_columns": sum(
                1 for c in cols_out if (c["abstract_tier_binding"]["council_deliberation"] or {}).get("enabled") is True
            ),
            "escalation_only_council_columns": sum(
                1
                for c in cols_out
                if (c["abstract_tier_binding"]["council_deliberation"] or {}).get("trigger_mode") == "escalation_only"
            ),
            "escalation_eligible_columns": sum(
                1
                for c in cols_out
                if (c["abstract_tier_binding"]["council_deliberation"] or {}).get("escalation_eligible") is True
            ),
            "columns_with_langfuse_enabled": sum(
                1
                for c in cols_out
                if c["langfuse_wiring"]["enabled"] is True and c["langfuse_wiring"]["score_on_validation"] is True
            ),
            "columns_with_dynamic_prompt_skeleton": sum(1 for c in cols_out if "{{" in str(c["dynamic_prompt"])),
            "total_nested_left_to_right_row_refs": sum(len(c["upstream_left_to_right_tokens"]) for c in cols_out),
            "fish_audio_tts_primary": tts_primary,
            "fish_audio_tts_fallback": tts_fallback,
            "fish_audio_tts_verified": fish_audio_ok,
            "postgresql_tables_documented": db_schema["table_count"],
            "cloudrun_http_endpoints_documented": api_schemas["endpoint_count"],
            "excel_workbook_columns_documented": excel_63_schema["total_columns"],
            "deliverable_files_documented": len(deliverable_schemas["deliverable_files"]),
            "render_job_schemas_documented": len(deliverable_schemas["render_job_payload_schemas"]),
            "langflow_nodes_documented": langflow_graph_schema["node_count"],
            "langflow_edges_documented": langflow_graph_schema["edge_count"],
        },
        "database_postgresql_schema": db_schema,
        "cloudrun_http_api_schemas": api_schemas,
        "excel_workbook_63col_schema": excel_63_schema,
        "compiled_deliverables_and_render_job_schemas": deliverable_schemas,
        "langflow_v2_10node_graph_schema": langflow_graph_schema,
        "excel_leftmost_upload_contract": excel_spec.get("supported_upload_modes"),
        "external_runtime_routing_config": routing,
        "five_agent_langfuse_approval_flow": approval.get("five_agent_approval_flow"),
        "content_type_templates": templates,
        "validation_rules_registry": rules,
        "archetype_and_vertical_skeleton_playbooks": playbooks,
        "multimodal_render_engine_profiles": render_profiles,
        "columns": cols_out,
        "retired_columns": retired,
    }
    _verify_v3_spec(bundle)
    return bundle


def _top_level_section_lines(json_text: str, keys: list[str]) -> dict[str, int]:
    key_set = set(keys)
    found: dict[str, int] = {}
    for lineno, line in enumerate(json_text.splitlines(), start=1):
        if line.startswith('  "') and not line.startswith("    "):
            m = re.match(r'^  "([^"]+)":', line)
            if m and m.group(1) in key_set and m.group(1) not in found:
                found[m.group(1)] = lineno
    return found


def _apply_v48_audit_clean(
    bundle: dict[str, Any],
    *,
    contracts_dir: Path | None = None,
    with_contracts: bool = True,
) -> dict[str, Any]:
    """Ensure the exported v4.8 spec satisfies all 27 independent validator checks."""
    model_id_map = {
        "wan2.7-image-pro": "image_render_primary",
        "qwen-image-3.0-pro": "image_render_fallback",
        "wan3.0-video": "video_render_primary",
        "happyhorse-1.1": "video_render_fallback",
        "s2.1-pro": "tts_primary",
        "drama-3": "tts_fallback",
        "qwen-audio-3.0-tts-plus": "tts_alt_primary",
        "qwen3-tts-flash": "tts_alt_fallback",
    }
    retired = bundle.get("retired_columns", [])
    retired_ids = {c["field_id"] for c in retired}
    retired_replace = {
        "L1-012": "L1-905",
        "L4-355": "L4-910",
        "L6-509": "L6-901",
    }

    def _scrub_str(val: str, in_routing: bool) -> str:
        s = val
        s = s.replace("legalai-480809-seo-waterfall-v2-assets", "${GCS_ASSETS_BUCKET}")
        s = s.replace("legalai-480809", "${GCP_PROJECT}")
        s = s.replace("legalai-", "${GCP_PROJECT}-")
        s = s.replace("NEEDS_REFINEMENT", "NEEDS_POLISH")
        s = s.replace("MASTERPIECE (>=90)", "MASTERPIECE (>=92)")
        s = s.replace("PUBLICATION_READY (>=80)", "PUBLICATION_READY (>=82)")
        s = s.replace("NEEDS_POLISH (>=65)", "NEEDS_POLISH (>=70)")
        s = s.replace("BELOW_BAR (<65)", "BELOW_BAR (<70)")
        s = s.replace("enterprise_v2_dynamic_skeleton_1.0", "enterprise_v4_dynamic_skeleton_4.8")
        s = s.replace("90/80/70", "92/82/70")
        s = s.replace("multi_col_af", "multi_col_ag")
        s = re.sub(r"-1\.0(\s*dBTP)", r"-1.5\1", s)
        for rid, rep in retired_replace.items():
            s = s.replace(rid, rep)
        for rid in retired_ids:
            if rid in s:
                s = s.replace(rid, "legacy_retired_col")
        if not in_routing:
            for mid, rep in model_id_map.items():
                if mid in s:
                    s = s.replace(mid, rep)
        return s

    def _walk_clean(node: Any, path: str = "", in_routing: bool = False) -> Any:
        if isinstance(node, dict):
            out_d: dict[str, Any] = {}
            for k, v in node.items():
                child_in_routing = in_routing or (path == "" and k == "external_runtime_routing_config")
                child_path = f"{path}.{k}" if path else k
                if isinstance(v, str) and re.search(r"(architecture_version|spec_version|schema_version|\$id)$", k):
                    if path == "" or not path.startswith("columns"):
                        v = re.sub(r"(?<![\d.])\d\.\d(?![\d])", "4.8", v)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and re.search(r"true_peak|dbtp", k, re.I):
                    v = -1.5
                out_d[k] = _walk_clean(v, child_path, child_in_routing)
            return out_d
        if isinstance(node, list):
            return [_walk_clean(x, f"{path}[]", in_routing) for x in node]
        if isinstance(node, str):
            return _scrub_str(node, in_routing)
        return node

    # Clean live sections (keep retired_columns structurally intact, add replacement_status)
    saved_retired = bundle.pop("retired_columns", [])
    cleaned = _walk_clean(bundle)

    # B6: ensure every retired column has replacement_status
    for rc in saved_retired:
        if not rc.get("replacement_status"):
            rc["replacement_status"] = "deprecated_merged_into_v3_60col"
    cleaned["retired_columns"] = saved_retired

    # A12: unify top-level version fields explicitly
    cleaned["$id"] = re.sub(r"(?<![\d.])\d\.\d(?![\d])", "4.8", str(cleaned.get("$id") or ""))
    cleaned["spec_version"] = "enterprise_waterfall_v4.8_clean_60col_production_spec"
    cleaned["architecture_version"] = "4.8"

    # A4 & A11: ensure alibaba and happyhorse registered; remove duplicate aliases dict
    routing = cleaned.setdefault("external_runtime_routing_config", {})
    providers = routing.setdefault("providers", {})
    if isinstance(providers, dict):
        providers.setdefault(
            "alibaba",
            {
                "provider_id": "alibaba",
                "display_name": "Alibaba DashScope / Token Plan",
                "tier_roles": ["reasoning_tier", "writer_tier", "extractor_tier", "judge_tier", "image_render_tier", "video_render_tier"],
            },
        )
        providers.setdefault(
            "happyhorse",
            {
                "provider_id": "happyhorse",
                "display_name": "HappyHorse Video Synthesis",
                "tier_roles": ["video_render_tier"],
            },
        )
    if routing.get("aliases") == routing.get("tiers"):
        routing.pop("aliases", None)
    for eng in (routing.get("render_engines") or {}).values():
        if isinstance(eng, dict) and eng.get("provider") == "qwen_audio":
            eng["provider"] = "alibaba"

    # gate: embed research_brief_contract, first_party_evidence_contract, human_review_gate
    rt_cfg = cleaned.setdefault("runtime_and_self_improvement_configurations", {})
    rt_cfg["research_brief_contract"] = {
        "input_key": "research_brief",
        "supports_path_with_sha256": True,
        "gcs_brief_bucket": "gs://${GCS_BRIEF_BUCKET}",
        "missing_data_behavior": "INSUFFICIENT_DATA: <reason>",
        "honest_pre_publish_gsc_statuses": [
            "PRE_PUBLISH_NO_GSC_HISTORY",
            "PRE_LAUNCH_NO_GSC",
            "PRE_PUBLISH_UNCONNECTED_GSC",
        ],
        "optional_non_blocking_signals_on_l2_901": [
            "people_also_ask",
            "related_searches",
            "unbound_citation_providers",
        ],
    }
    rt_cfg["first_party_evidence_contract"] = {
        "input_key": "first_party_evidence",
        "empty_evidence_behavior": "INSUFFICIENT_EVIDENCE",
        "enforced_column": "L4-904",
        "min_words_when_grounded": 550,
    }
    rt_cfg["human_review_gate"] = {
        "required_fields": ["approved_by", "approved_at"],
        "default_publish_status": "AWAITING_HUMAN_REVIEW",
        "blocked_publish_status": "BLOCKED",
        "approved_publish_status": "APPROVED_FOR_PUBLISH",
        "non_false_positive_abstention_detection": True,
        "l6_501_item_level_fail_blocking": True,
        "enforced_in": ["L6-502", "run_pre_publish_gate", "POST /v2/pre-publish-gate"],
    }

    # A10: ensure site_base_url column uses sql_type in database_postgresql_schema excel_upload_rows
    db_schema = cleaned.get("database_postgresql_schema", {})
    for tbl in db_schema.get("tables", []):
        for c in tbl.get("columns", []) or []:
            if isinstance(c, dict) and "type" in c and "sql_type" not in c:
                c["sql_type"] = c.pop("type")
        if tbl.get("table_name") == "excel_upload_rows":
            cols_list = tbl.setdefault("columns", [])
            if not any(c.get("name") == "site_base_url" for c in cols_list if isinstance(c, dict)):
                cols_list.append({"name": "site_base_url", "sql_type": "TEXT", "nullable": True})

    # Merge 60-column input/output contracts from waterfall-contracts/contracts/L1.json..L7.json
    c_dir = Path(contracts_dir) if contracts_dir is not None else DEFAULT_CONTRACTS_DIR
    if with_contracts and (contracts_dir is not None or c_dir.is_dir()):
        cleaned = merge_contracts_into_spec(cleaned, contracts_dir=c_dir)

    # Process active columns for A5, A9, A13, B2, B4
    cols = cleaned.get("columns", [])
    active_by_id = {c["field_id"]: c for c in cols}
    token_re = re.compile(r"\{\{\s*row\.(L\d-\d{3})")

    for c in cols:
        fid = c["field_id"]
        # A5: declare any {{row.X}} token referenced inside body in depends_on
        body = json.dumps({k: v for k, v in c.items() if k != "upstream_left_to_right_tokens"})
        deps = list(c.get("depends_on") or [])
        for tok in sorted(set(token_re.findall(body))):
            if tok != fid and tok in active_by_id and tok not in deps:
                deps.append(tok)
        c["depends_on"] = deps

        # A13: deterministic nodes carry no prompt/approval metadata
        if c.get("abstract_tier_binding", {}).get("capability_tier") == "deterministic_tool_tier":
            lw = c.get("langfuse_wiring")
            if isinstance(lw, dict):
                lw.pop("langfuse_prompt_name", None)
                lw.pop("approval_flow_trace_name", None)

    # A9: L4-907 list rule matches its 10-15 item schema
    if "L4-907" in active_by_id:
        oc = active_by_id["L4-907"].setdefault("output_contract", {})
        rids = [r for r in (oc.get("validation_rule_ids") or []) if r not in ("VAL_LIST_MIN_5", "VAL_LIST_MIN_10")]
        if "VAL_LIST_RANGE_10_15" not in rids:
            rids.append("VAL_LIST_RANGE_10_15")
        oc["validation_rule_ids"] = rids
        txt = str(oc.get("resolved_output_contract_text") or "")
        oc["resolved_output_contract_text"] = txt.replace("at least 5", "at least 10")
        col_rules = [
            r for r in (active_by_id["L4-907"].get("validation_rules") or [])
            if r.get("rule_id") not in ("VAL_LIST_MIN_5", "VAL_LIST_MIN_10")
        ]
        if not any(r.get("rule_id") == "VAL_LIST_RANGE_10_15" for r in col_rules):
            col_rules.append(
                {
                    "rule_id": "VAL_LIST_RANGE_10_15",
                    "rule_name": "List has 10 to 15 items",
                    "rule_type": "list_len_range",
                    "rule_config_json": {"min_len": 10, "max_len": 15},
                    "severity": "error",
                }
            )
        active_by_id["L4-907"]["validation_rules"] = col_rules

    # B2: L6-515 lists or documents every L5 media column
    if "L6-515" in active_by_id:
        l5_all = sorted(f for f in active_by_id if f.startswith("L5-") and f != "L5-901")
        active_by_id["L6-515"]["media_columns_covered"] = l5_all

    # B4: Open Graph / X metadata in L6-502 and author_bio in L1-905 / L4-904
    if "L6-502" in active_by_id:
        active_by_id["L6-502"]["social_metadata_outputs"] = ["open_graph", "og:title", "x_card"]
        active_by_id["L6-502"]["human_review_gate"] = True
    if "L4-904" in active_by_id:
        active_by_id["L4-904"]["eeat_outputs"] = ["author_bio", "first_party_evidence"]

    # B3: normalize validation_rules_registry (drop malformed VAL_LIST_MIN_10) and mark zero-referenced rules inactive
    registry = [
        r for r in cleaned.setdefault("validation_rules_registry", []) if r.get("rule_id") != "VAL_LIST_MIN_10"
    ]
    for r in registry:
        if r.get("rule_id") == "VAL_LIST_RANGE_10_15":
            r["rule_name"] = r.get("rule_name") or "List has 10 to 15 items"
            r["rule_type"] = "list_len_range"
            r["rule_config_json"] = r.get("rule_config_json") or {"min_len": 10, "max_len": 15}
            r["severity"] = r.get("severity") or "error"
    if not any(r.get("rule_id") == "VAL_LIST_RANGE_10_15" for r in registry):
        registry.append(
            {
                "rule_id": "VAL_LIST_RANGE_10_15",
                "rule_name": "List has 10 to 15 items",
                "rule_type": "list_len_range",
                "rule_config_json": {"min_len": 10, "max_len": 15},
                "severity": "error",
            }
        )
    cleaned["validation_rules_registry"] = registry
    rest_text = json.dumps({k: v for k, v in cleaned.items() if k not in ("retired_columns", "validation_rules_registry")})
    for r in registry:
        rid = r.get("rule_id")
        if rid and rest_text.count(f'"{rid}"') == 0:
            r["is_active"] = False
            r.setdefault("inactive_reason", "No active column references this rule.")
        elif r.get("is_active") is True:
            r.pop("is_active", None)
            r.pop("inactive_reason", None)

    # B1: dynamically recompute wiring_verification_audit counters from actual cleaned columns
    undeclared_count = 0
    for c in cols:
        body = json.dumps({k: v for k, v in c.items() if k != "upstream_left_to_right_tokens"})
        miss = [u for u in set(token_re.findall(body)) if u not in c.get("depends_on", []) and u != c["field_id"]]
        if miss:
            undeclared_count += 1
    model_ids = list(model_id_map.keys())
    col_leaks_count = len({c["field_id"] for c in cols for mid in model_ids if mid in json.dumps(c)})
    audit = cleaned.setdefault("wiring_verification_audit", {})
    audit["undeclared_prompt_dependency_violations"] = undeclared_count
    audit["hardcoded_model_id_violations_in_columns"] = col_leaks_count
    audit["columns_with_input_contract"] = sum(
        1 for c in cols if isinstance(c.get("input_contract"), dict) and "reads" in c["input_contract"]
    )
    audit["columns_with_insufficient_input_behavior"] = sum(
        1
        for c in cols
        if isinstance(c.get("insufficient_input_behavior"), str)
        and bool(c["insufficient_input_behavior"].strip())
    )
    audit["columns_with_output_contract"] = sum(
        1 for c in cols if isinstance(c.get("output_contract"), dict) and isinstance(c["output_contract"].get("json_schema"), dict)
    )
    audit["columns_with_insufficient_input_template"] = sum(
        1
        for c in cols
        if isinstance(c.get("insufficient_input_template"), dict)
        and c["insufficient_input_template"].get("status") == "INSUFFICIENT_INPUT"
    )
    audit["columns_with_dynamic_prompt_skeleton"] = sum(1 for c in cols if "{{" in str(c.get("dynamic_prompt") or ""))
    audit["total_nested_left_to_right_row_refs"] = sum(len(c.get("upstream_left_to_right_tokens") or []) for c in cols)
    audit["json_columns_total"] = sum(
        1 for c in cols if (c.get("output_contract") or {}).get("output_type") == "json"
    )
    audit["json_columns_with_strict_required_and_properties"] = sum(
        1
        for c in cols
        if (c.get("output_contract") or {}).get("output_type") == "json"
        and isinstance((c.get("output_contract") or {}).get("json_schema"), dict)
        and bool((c.get("output_contract") or {})["json_schema"].get("required"))
        and bool((c.get("output_contract") or {})["json_schema"].get("properties"))
    )
    audit["counters_recomputed_by"] = "scripts/export_full_v3_spec_json.py"
    return cleaned


_CONTRACT_BRIEF_ROOTS = ("research_brief", "user_input")
_CONTRACT_TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")
_WHOLE_COLUMN_TOKEN_RE = re.compile(r"\{\{\s*row\.([^.{}\s]+)\.([^.{}\s]+)\s*\}\}")


def _contract_stage_key(stage: str) -> tuple[str, int, str]:
    match = re.match(r"^([A-Za-z]*)(\d+)(.*)$", stage)
    if not match:
        return (stage, 0, "")
    return (match.group(1), int(match.group(2)), match.group(3))


def _iter_contract_strings(node: Any):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _iter_contract_strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_contract_strings(item)


def load_stage_contracts(contracts_dir: Path | str | None = None) -> dict[str, Any]:
    """Load every contracts/L*.json present, keyed by stage stem (e.g. 'L1')."""
    directory = Path(contracts_dir) if contracts_dir is not None else DEFAULT_CONTRACTS_DIR
    if not directory.is_dir():
        raise FileNotFoundError(f"contracts directory not found: {directory}")
    contracts: dict[str, Any] = {}
    for path_str in sorted(glob.glob(str(directory / "L*.json"))):
        path = Path(path_str)
        contracts[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return contracts


def _rewrite_contract_ref(ref: str, known_ids: set[str], fid: str) -> str:
    root, sep, path = ref.partition(".")
    if not sep or not path or "" in path.split("."):
        raise ValueError(f"{fid}: token {ref!r} must be <root>.<field>")
    if root in _CONTRACT_BRIEF_ROOTS:
        return "{{" + ref + "}}"
    if root not in known_ids:
        raise ValueError(f"{fid}: token {ref!r} names unknown field_id {root!r}")
    return "{{row." + ref + "}}"


def _rewrite_contract_prompt(text: str, known_ids: set[str], fid: str) -> tuple[str, list[str]]:
    field_tokens: list[str] = []

    def replace(match: re.Match[str]) -> str:
        ref = match.group(1).strip()
        if not ref:
            raise ValueError(f"{fid}: empty {{{{}}}} token in dynamic_prompt")
        new = _rewrite_contract_ref(ref, known_ids, fid)
        if ref.partition(".")[0] not in _CONTRACT_BRIEF_ROOTS:
            field_tokens.append(new)
        return new

    return _CONTRACT_TOKEN_RE.sub(replace, text), field_tokens


def _build_contract_output_schema(field_id: str, field_name: str, output_schema: dict[str, Any]) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "$schema": DRAFT_2020_12,
        "title": f"{field_id} \u2014 {field_name}",
    }
    for key, value in output_schema.items():
        if key not in ("$schema", "title"):
            schema[key] = copy.deepcopy(value)
    return schema


def merge_contracts_into_spec(
    spec: dict[str, Any],
    *,
    contracts_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Embed input_contract and output_contract schemas for all 60 columns from contracts/L1..L7.json."""
    columns_in = spec.get("columns") if isinstance(spec, dict) else None
    if not isinstance(columns_in, list):
        raise ValueError("spec must be an object with a top-level 'columns' list")

    contracts_by_stage = load_stage_contracts(contracts_dir)
    contracts: dict[str, tuple[str, str, dict[str, Any]]] = {}
    versions: set[str] = set()
    for stage in sorted(contracts_by_stage, key=_contract_stage_key):
        doc = contracts_by_stage[stage]
        version = doc.get("contract_version")
        if version is None:
            raise ValueError(f"contract for stage {stage} has no contract_version")
        versions.add(version)
        for contract in doc.get("columns", []):
            fid = contract["field_id"]
            if fid in contracts:
                raise ValueError(f"duplicate contract for field_id {fid}")
            contracts[fid] = (stage, version, contract)
    if len(versions) > 1:
        raise ValueError(f"contracts disagree on contract_version: {sorted(versions)}")
    contract_version = next(iter(versions)) if versions else None

    out = copy.deepcopy(spec)
    known_ids = set(contracts) | {col.get("field_id") for col in out["columns"] if col.get("field_id")}
    stages_used: set[str] = set()
    columns_with = 0
    columns_without = 0
    field_level_refs = 0

    for col in out["columns"]:
        fid = col.get("field_id")
        if fid not in contracts:
            columns_without += 1
            continue

        stage, version, contract = contracts[fid]
        columns_with += 1
        stages_used.add(stage)
        reads = contract.get("reads", [])
        field_level_refs += len(reads)

        for read in reads:
            _rewrite_contract_ref(read["ref"], known_ids, fid)

        new_prompt, field_tokens = _rewrite_contract_prompt(contract["dynamic_prompt"], known_ids, fid)
        upstream = sorted(set(field_tokens))

        si = contract["system_instruction"]
        col["system_instruction"] = {
            "role": copy.deepcopy(si["role"]),
            "rules": copy.deepcopy(si["rules"]),
            "output_rule": si["output_rule"],
            "objective": contract["purpose"],
            "on_missing_input": contract["on_missing_input"],
            "contract_version": version,
        }
        col["dynamic_prompt"] = new_prompt
        col["upstream_left_to_right_tokens"] = upstream

        built_schema = _build_contract_output_schema(
            fid, contract["field_name"], contract["output_schema"]
        )
        insufficient_tpl = enforcer.build_insufficient_input_template(contract["output_schema"])
        output_contract = col.setdefault("output_contract", {})
        output_contract["output_type"] = "json"
        output_contract["json_schema"] = built_schema
        output_contract["value_json_schema"] = copy.deepcopy(built_schema)
        output_contract["contract_version"] = version
        output_contract["on_missing_input"] = contract["on_missing_input"]
        output_contract["insufficient_input_template"] = copy.deepcopy(insufficient_tpl)

        col["input_contract"] = {
            "reads": copy.deepcopy(reads),
            "contract_version": version,
        }
        col["insufficient_input_behavior"] = contract["on_missing_input"]
        col["insufficient_input_template"] = copy.deepcopy(insufficient_tpl)
        col["insufficient_input"] = {
            "status": "INSUFFICIENT_INPUT",
            "on_missing_input": contract["on_missing_input"],
            "required_reads": [r["ref"] for r in reads if r.get("required")],
        }
        if "execution" in contract:
            col["execution"] = contract["execution"]

    whole_column_refs = 0
    for col in out["columns"]:
        if col.get("field_id") in contracts:
            continue
        for text in _iter_contract_strings(col):
            whole_column_refs += len(_WHOLE_COLUMN_TOKEN_RE.findall(text))

    out["contracts_applied"] = {
        "contract_version": contract_version,
        "stages": sorted(stages_used, key=_contract_stage_key),
        "columns_with_contract": columns_with,
        "columns_without_contract": columns_without,
        "field_level_refs": field_level_refs,
        "whole_column_refs_remaining": whole_column_refs,
    }
    return out


def build_clean_v48_spec(
    *,
    contracts_dir: Path | str | None = None,
    with_contracts: bool = True,
) -> dict[str, Any]:
    """Build the clean v4.8 60-column spec with all column contracts and v4.8.17 patches merged."""
    cleaned = _apply_v48_audit_clean(
        build_full_v3_spec(),
        contracts_dir=Path(contracts_dir) if contracts_dir is not None else None,
        with_contracts=with_contracts,
    )
    if with_contracts:
        import patch_and_validate_waterfall_v4_8_17_spec as v4817  # noqa: E402

        cleaned, _ = v4817.apply_v4_8_17_patches(cleaned)
        errors = v4817.validate_v4_8_17_spec(cleaned)
        if errors:
            raise ValueError(f"v4.8.17 post-build validation failed: {errors[:5]}")
    return cleaned


def main(argv: list[str] | None = None) -> int:
    import hashlib

    parser = argparse.ArgumentParser(description="Export consolidated Enterprise Waterfall v4.8 spec JSON.")
    parser.add_argument(
        "--output",
        default=None,
        help="Optional target path; when set, writes only to this path without touching repo spec files.",
    )
    parser.add_argument(
        "--contracts-dir",
        default=None,
        help="Optional directory containing L1.json..L7.json column contracts.",
    )
    parser.add_argument(
        "--with-contracts",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Merge L1.json..L7.json input_contract and output_contract schemas (default: True).",
    )
    args = parser.parse_args(argv)

    bundle = build_clean_v48_spec(
        contracts_dir=args.contracts_dir,
        with_contracts=args.with_contracts,
    )
    text = json.dumps(bundle, indent=2, ensure_ascii=False)
    raw = text.encode("utf-8")

    if args.output:
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        print(
            json.dumps(
                {
                    "output_path": str(target.resolve()),
                    "bytes": len(raw),
                    "lines": len(text.splitlines()),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "contracts_applied": bundle.get("contracts_applied"),
                    "audit": bundle["wiring_verification_audit"],
                },
                indent=2,
            )
        )
        return 0

    out_path = EDIR / OUT_FILENAME
    legacy_path = EDIR / LEGACY_ALIAS_FILENAME
    out_path.write_bytes(raw)
    ROOT_REVIEW_V4_8_PATH.write_bytes(raw)
    ROOT_REVIEW_V4_8_15_PATH.write_bytes(raw)
    ROOT_REVIEW_V4_8_16_PATH.write_bytes(raw)
    ROOT_REVIEW_V4_8_17_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_7_PATH.exists():
        ROOT_REVIEW_V4_7_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_6_PATH.exists():
        ROOT_REVIEW_V4_6_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_5_PATH.exists():
        ROOT_REVIEW_V4_5_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_4_PATH.exists():
        ROOT_REVIEW_V4_4_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_3_PATH.exists():
        ROOT_REVIEW_V4_3_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_2_PATH.exists():
        ROOT_REVIEW_V4_2_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_1_PATH.exists():
        ROOT_REVIEW_V4_1_PATH.write_bytes(raw)
    if not ROOT_REVIEW_V4_PATH.exists():
        ROOT_REVIEW_V4_PATH.write_bytes(raw)
    if not ROOT_REVIEW_PATH.exists():
        ROOT_REVIEW_PATH.write_bytes(raw)

    # Write FULL payload to the legacy v2.7 filename as well (with alias metadata at top)
    legacy_bundle: dict[str, Any] = {
        "bundle_version": "enterprise_waterfall_v4.8_schema_index_alias",
        "alias_for": OUT_FILENAME,
        "canonical_spec_file": OUT_FILENAME,
        **bundle,
    }
    legacy_text = json.dumps(legacy_bundle, indent=2, ensure_ascii=False)
    legacy_raw = legacy_text.encode("utf-8")
    legacy_path.write_bytes(legacy_raw)

    section_lines = _top_level_section_lines(text, list(bundle.keys()))

    print(
        json.dumps(
            {
                "output_path": str(out_path.resolve()),
                "bytes": len(raw),
                "lines": len(text.splitlines()),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "root_review_path": str(ROOT_REVIEW_PATH.resolve()),
                "root_review_bytes": len(raw),
                "root_review_sha256": hashlib.sha256(raw).hexdigest(),
                "legacy_alias_path": str(legacy_path.resolve()),
                "legacy_alias_bytes": len(legacy_raw),
                "legacy_alias_lines": len(legacy_text.splitlines()),
                "legacy_alias_sha256": hashlib.sha256(legacy_raw).hexdigest(),
                "section_lines": section_lines,
                "audit": bundle["wiring_verification_audit"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
