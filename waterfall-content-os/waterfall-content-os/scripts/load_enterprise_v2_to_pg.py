#!/usr/bin/env python3
"""
Idempotent PostgreSQL loader & SQL generator for Enterprise Waterfall v3.0 data.

Reads:
  - model_routing_config_v2.json (external runtime tier -> model mapping + council presets)
  - validation_rules_registry_v2.json
  - content_type_templates_v2.json
  - field_library_v2.json (60 active v3 columns + 176 retired legacy v1 columns; decoupled from concrete model IDs)

Supports:
  --dry-run            Validate all JSON inputs & build SQL in memory (no DB / file writes)
  --emit-sql <path>    Write deterministic, idempotent PostgreSQL UPSERT script to <path>
  --apply              Execute generated SQL against PostgreSQL via DATABASE_URL (psycopg)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "imports" / "enterprise_v2"
DEFAULT_SCHEMA_MIGRATION = PROJECT_ROOT / "packages" / "db" / "migrations" / "002_enterprise_v2_schema.sql"

ALLOWED_FIELD_MODES = frozenset({
    "input",
    "research",
    "derived",
    "generated",
    "media",
    "validation",
    "audit",
    "content",
    "deterministic_tool",
})

ALLOWED_OUTPUT_TYPES = frozenset({
    "string",
    "json",
    "list",
    "url",
    "binary",
    "html",
    "markdown",
    "text",
})

ALLOWED_RULE_TYPES = frozenset({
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
})

ALLOWED_SEVERITIES = frozenset({"hard_fail", "error", "warning", "info"})
ALLOWED_REGISTRY_MODALITIES = frozenset({"text", "image", "video", "audio", "data"})
ALLOWED_EMPTY_BEHAVIORS = frozenset({"fail", "skip", "default"})
ALLOWED_REASONING_EFFORTS = frozenset({"none", "low", "medium", "high"})
ALLOWED_LANGFUSE_OBS_TYPES = frozenset({"generation", "span", "event"})
ALLOWED_COUNCIL_MODES = frozenset({"single_model", "multi_model_deliberation"})
ALLOWED_COUNCIL_TRIGGER_MODES = frozenset({"escalation_only", "always", "disabled"})

PROVIDER_CATALOG: Dict[str, Dict[str, Any]] = {
    "zhipu": {
        "display_name": "Zhipu GLM",
        "auth_type": "bearer",
        "rate_limit_rpm": 400,
    },
    "bytedance": {
        "display_name": "ByteDance Dola",
        "auth_type": "bearer",
        "rate_limit_rpm": 400,
    },
    "alibaba": {
        "display_name": "Alibaba DashScope",
        "auth_type": "api_key",
        "rate_limit_rpm": 300,
    },
    "qwen_token_plan": {
        "display_name": "Alibaba Qwen Token-Plan via stateless-llm-proxy",
        "auth_type": "bearer",
        "rate_limit_rpm": 600,
    },
    "happyhorse": {
        "display_name": "HappyHorse",
        "auth_type": "api_key",
        "rate_limit_rpm": 60,
    },
    "fish_audio": {
        "display_name": "Fish Audio",
        "auth_type": "bearer",
        "rate_limit_rpm": 240,
    },
    "local_stdlib": {
        "display_name": "Python Stdlib Deterministic Tool",
        "auth_type": "api_key",
        "rate_limit_rpm": 10000,
    },
}

TIER_MODALITY_MAP: Dict[str, str] = {
    "reasoning_tier": "text",
    "writer_tier": "text",
    "extractor_tier": "text",
    "judge_tier": "text",
    "deterministic_tool_tier": "deterministic_tool",
    "image_render_tier": "image",
    "video_render_tier": "video",
    "tts_tier": "audio",
}

TEMPLATE_ENTITY_TYPE_MAP: Dict[str, str] = {
    "landing_page_sales": "landing_page",
    "main_service_page": "service_page",
    "informational_blog": "blog_article",
    "technical_deep_dive": "technical_guide",
}


class LoaderValidationError(Exception):
    """Raised when input JSON violates schema or referential integrity rules."""


def infer_provider_from_model(model_id: str) -> str:
    lower = model_id.lower()
    if lower.startswith("glm-"):
        return "zhipu"
    if lower.startswith("dola-"):
        return "bytedance"
    if lower in ("s2.1-pro", "drama-3") or lower.startswith("fish-audio-"):
        return "fish_audio"
    if "token-plan" in lower and lower.startswith("qwen"):
        return "qwen_token_plan"
    if lower.startswith("wan") or lower.startswith("qwen") or lower.startswith("z-image"):
        return "alibaba"
    if lower.startswith("happyhorse-"):
        return "happyhorse"
    if lower == "python_stdlib_tool" or "stdlib" in lower:
        return "local_stdlib"
    return "zhipu"


def infer_registry_modality_from_model(model_id: str, tier_name: Optional[str] = None) -> str:
    """Return a modality value valid for PostgreSQL model_registry CHECK constraint."""
    lower = model_id.lower()
    if lower == "python_stdlib_tool" or "stdlib" in lower:
        return "data"
    if "image" in lower:
        return "image"
    if "video" in lower or "t2v" in lower or "i2v" in lower or "r2v" in lower or lower.startswith("happyhorse-"):
        return "video"
    if lower in ("s2.1-pro", "drama-3") or "fish-audio" in lower or "audio" in lower or "tts" in lower:
        return "audio"
    if lower.startswith("glm-") or lower.startswith("dola-"):
        return "text"
    if tier_name and tier_name in TIER_MODALITY_MAP:
        mapped = TIER_MODALITY_MAP[tier_name]
        return "data" if mapped == "deterministic_tool" else mapped
    return "text"


def infer_field_modality(capability_tier: Optional[str], render_tier: Optional[str]) -> str:
    if render_tier and render_tier in TIER_MODALITY_MAP:
        return TIER_MODALITY_MAP[render_tier]
    if capability_tier and capability_tier in TIER_MODALITY_MAP:
        return TIER_MODALITY_MAP[capability_tier]
    return "text"


def humanize_model_name(model_id: str) -> str:
    special = {
        "s2.1-pro": "Fish Audio S2.1 Pro",
        "drama-3": "Fish Audio Drama 3",
        "python_stdlib_tool": "Python Stdlib Tool",
    }
    if model_id in special:
        return special[model_id]
    parts = model_id.replace("_", "-").split("-")
    acronyms = {
        "glm": "GLM",
        "t2v": "T2V",
        "i2v": "I2V",
        "r2v": "R2V",
        "tts": "TTS",
        "pro": "Pro",
        "s2.1": "S2.1",
    }
    rendered = [acronyms.get(p.lower(), p.capitalize()) for p in parts]
    return " ".join(rendered)[:100]


def sql_str(value: Optional[str]) -> str:
    if value is None:
        return "NULL"
    cleaned = str(value).replace("\x00", "")
    return "'" + cleaned.replace("'", "''") + "'"


def sql_bool(value: bool) -> str:
    return "true" if value else "false"


def sql_int(value: Optional[int]) -> str:
    if value is None:
        return "NULL"
    return str(int(value))


def sql_num(value: Optional[float], places: int = 2) -> str:
    if value is None:
        return "NULL"
    return f"{float(value):.{places}f}"


def sql_text_array(values: Optional[Sequence[str]]) -> str:
    if not values:
        return "'{}'::text[]"
    escaped = ", ".join(sql_str(str(v)) for v in values)
    return f"ARRAY[{escaped}]::text[]"


def sql_jsonb(value: Any, allow_null: bool = False) -> str:
    if value is None:
        return "NULL" if allow_null else "'{}'::jsonb"
    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return f"{sql_str(payload)}::jsonb"


def validate_thinking_config(thinking: Any, owner_label: str, errors: List[str]) -> Dict[str, Any]:
    if not isinstance(thinking, dict):
        errors.append(f"{owner_label} missing required thinking object")
        return {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"}

    enabled = thinking.get("enabled")
    budget_tokens = thinking.get("budget_tokens")
    reasoning_effort = thinking.get("reasoning_effort")

    if not isinstance(enabled, bool):
        errors.append(f"{owner_label} thinking.enabled must be a boolean, got {enabled!r}")
        enabled = False

    if isinstance(budget_tokens, bool) or not isinstance(budget_tokens, int) or budget_tokens < 0:
        errors.append(f"{owner_label} thinking.budget_tokens must be a non-negative integer, got {budget_tokens!r}")
        budget_tokens = 0
    elif enabled and budget_tokens <= 0:
        errors.append(f"{owner_label} thinking.enabled=true requires budget_tokens > 0, got {budget_tokens}")
    elif not enabled and budget_tokens != 0:
        errors.append(f"{owner_label} thinking.enabled=false requires budget_tokens == 0, got {budget_tokens}")

    if reasoning_effort not in ALLOWED_REASONING_EFFORTS:
        errors.append(
            f"{owner_label} thinking.reasoning_effort invalid: {reasoning_effort!r} "
            f"(allowed: {sorted(ALLOWED_REASONING_EFFORTS)})"
        )
        reasoning_effort = "none"

    return {
        "enabled": enabled,
        "budget_tokens": budget_tokens,
        "reasoning_effort": reasoning_effort,
    }


def validate_langfuse_config(langfuse: Any, owner_label: str, errors: List[str]) -> Dict[str, Any]:
    if not isinstance(langfuse, dict):
        errors.append(f"{owner_label} missing required execution_config.langfuse object")
        return {
            "enabled": False,
            "trace_name": "",
            "observation_type": "generation",
            "tags": [],
            "score_on_validation": False,
        }

    enabled = langfuse.get("enabled")
    trace_name = langfuse.get("trace_name")
    observation_type = langfuse.get("observation_type")
    tags = langfuse.get("tags")
    score_on_validation = langfuse.get("score_on_validation")

    if not isinstance(enabled, bool):
        errors.append(f"{owner_label} langfuse.enabled must be a boolean, got {enabled!r}")
        enabled = False
    if not isinstance(trace_name, str) or not trace_name.strip():
        if observation_type != "span" and enabled:
            errors.append(f"{owner_label} langfuse.trace_name must be a non-empty string")
        trace_name = ""
    if observation_type not in ALLOWED_LANGFUSE_OBS_TYPES:
        errors.append(
            f"{owner_label} langfuse.observation_type invalid: {observation_type!r} "
            f"(allowed: {sorted(ALLOWED_LANGFUSE_OBS_TYPES)})"
        )
        observation_type = "generation"
    if not isinstance(tags, list) or not all(isinstance(t, str) and t.strip() for t in tags):
        errors.append(f"{owner_label} langfuse.tags must be a list of non-empty strings")
        tags = []
    if not isinstance(score_on_validation, bool):
        errors.append(f"{owner_label} langfuse.score_on_validation must be a boolean, got {score_on_validation!r}")
        score_on_validation = False

    return {
        "enabled": enabled,
        "trace_name": trace_name,
        "observation_type": observation_type,
        "tags": tags,
        "score_on_validation": score_on_validation,
    }


def validate_council_deliberation_config(
    council: Any,
    owner_label: str,
    tier_names: Set[str],
    preset_names: Set[str],
    errors: List[str],
) -> Dict[str, Any]:
    if not isinstance(council, dict):
        errors.append(f"{owner_label} missing required execution_config.council_deliberation object")
        return {"enabled": False, "trigger_mode": "escalation_only", "escalation_eligible": False}

    enabled = council.get("enabled")
    if not isinstance(enabled, bool):
        errors.append(f"{owner_label} council_deliberation.enabled must be a boolean, got {enabled!r}")
        enabled = False

    # Enforce decoupled v3 rule: no concrete model IDs inside field-level council configs.
    for forbidden_key in ("model_id", "primary_model", "fallback_model", "synthesis_model"):
        if forbidden_key in council and council[forbidden_key] is not None:
            errors.append(f"{owner_label} council_deliberation must not hardcode '{forbidden_key}'")

    if "trigger_mode" in council:
        trigger_mode = council.get("trigger_mode")
        if trigger_mode not in ALLOWED_COUNCIL_TRIGGER_MODES:
            errors.append(
                f"{owner_label} council_deliberation.trigger_mode invalid: {trigger_mode!r} "
                f"(allowed: {sorted(ALLOWED_COUNCIL_TRIGGER_MODES)})"
            )
        esc = council.get("escalation_eligible")
        if not isinstance(esc, bool):
            errors.append(f"{owner_label} council_deliberation.escalation_eligible must be a boolean")
            esc = False
        preset = council.get("council_preset")
        if preset is not None and preset_names and preset not in preset_names:
            errors.append(f"{owner_label} council_deliberation references unknown council_preset '{preset}'")
        return {
            "enabled": enabled,
            "trigger_mode": str(trigger_mode or "escalation_only"),
            "escalation_eligible": esc,
            "council_preset": preset,
        }

    # Legacy v2 fallback shape (if ever supplied)
    mode = council.get("mode", "single_model")
    if mode not in ALLOWED_COUNCIL_MODES:
        errors.append(f"{owner_label} council_deliberation.mode invalid: {mode!r}")
    if "participants" in council and isinstance(council["participants"], list):
        for p_idx, part in enumerate(council["participants"]):
            if isinstance(part, dict):
                ctier = part.get("capability_tier")
                if ctier and ctier not in tier_names:
                    errors.append(f"{owner_label} council participant[{p_idx}] unknown capability_tier '{ctier}'")
    return {"enabled": enabled, "mode": mode, "escalation_eligible": enabled}


def load_json_file(path: Path) -> Any:
    if not path.is_file():
        raise LoaderValidationError(f"Required input file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        raise LoaderValidationError(f"Invalid JSON in {path}: {exc}") from exc


def build_model_and_provider_records(
    routing_cfg: Dict[str, Any],
    fields: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    routing_version = str(routing_cfg.get("version") or "2026.12")
    tiers_map = routing_cfg.get("tiers") or routing_cfg.get("aliases")
    if not isinstance(tiers_map, dict) or not tiers_map:
        raise LoaderValidationError("model_routing_config_v2.json must contain a non-empty 'tiers' or 'aliases' object")

    models_by_id: Dict[str, Dict[str, Any]] = {}
    tier_rows: List[Dict[str, Any]] = []

    def ensure_model(
        model_id: str,
        tier_name: Optional[str],
        role: str,
        tier_cfg: Optional[Dict[str, Any]] = None,
        extra_aliases: Optional[List[str]] = None,
    ) -> None:
        provider_id = infer_provider_from_model(model_id)
        modality = infer_registry_modality_from_model(model_id, tier_name)
        max_tokens = tier_cfg.get("max_tokens") if isinstance(tier_cfg, dict) else None
        if model_id not in models_by_id:
            models_by_id[model_id] = {
                "id": model_id,
                "provider_id": provider_id,
                "display_name": humanize_model_name(model_id),
                "modality": modality,
                "max_output_tokens": int(max_tokens) if max_tokens is not None else None,
                "alias_name": tier_name,
                "routing_version": routing_version,
                "primary_for_tiers": [],
                "fallback_for_tiers": [],
                "render_for_tiers": [],
                "candidate_for_tiers": [],
                "external_aliases": [],
                "tier_configs": {},
            }
        rec = models_by_id[model_id]
        if max_tokens is not None:
            prev = rec["max_output_tokens"]
            rec["max_output_tokens"] = max(prev, int(max_tokens)) if prev is not None else int(max_tokens)
        if extra_aliases:
            for alias_id in extra_aliases:
                if alias_id and alias_id != model_id and alias_id not in rec["external_aliases"]:
                    rec["external_aliases"].append(alias_id)
        if tier_name:
            if role == "primary":
                if tier_name not in rec["primary_for_tiers"]:
                    rec["primary_for_tiers"].append(tier_name)
                if not rec["alias_name"] or rec["alias_name"] not in rec["primary_for_tiers"]:
                    rec["alias_name"] = tier_name
            elif role == "fallback":
                if tier_name not in rec["fallback_for_tiers"]:
                    rec["fallback_for_tiers"].append(tier_name)
                if not rec["alias_name"]:
                    rec["alias_name"] = tier_name
            elif role in ("render_primary", "render_fallback"):
                if tier_name not in rec["render_for_tiers"]:
                    rec["render_for_tiers"].append(tier_name)
                if not rec["alias_name"] or role == "render_primary":
                    rec["alias_name"] = tier_name
            elif role == "candidate":
                if tier_name not in rec["candidate_for_tiers"]:
                    rec["candidate_for_tiers"].append(tier_name)
                if not rec["alias_name"]:
                    rec["alias_name"] = tier_name
            if isinstance(tier_cfg, dict):
                rec["tier_configs"][tier_name] = {
                    k: v for k, v in tier_cfg.items() if k not in ("primary", "fallback")
                }

    for tier_name, cfg in tiers_map.items():
        if not isinstance(cfg, dict):
            raise LoaderValidationError(f"Tier '{tier_name}' config must be a JSON object")
        primary_id = cfg.get("primary")
        fallback_id = cfg.get("fallback")
        if not primary_id or not isinstance(primary_id, str):
            raise LoaderValidationError(f"Tier '{tier_name}' is missing a valid 'primary' model id")

        ensure_model(primary_id, tier_name, "primary", cfg)
        if fallback_id:
            ensure_model(str(fallback_id), tier_name, "fallback", cfg)

        for cand in cfg.get("candidate_pool") or []:
            if isinstance(cand, str) and cand.strip():
                ensure_model(cand, tier_name, "candidate", cfg)

        render_primary = cfg.get("render_model")
        render_primary_alias = cfg.get("render_model_id")
        if isinstance(render_primary, str) and render_primary.strip():
            ensure_model(
                render_primary,
                tier_name,
                "render_primary",
                cfg,
                extra_aliases=[render_primary_alias] if isinstance(render_primary_alias, str) else None,
            )

        render_fallback = cfg.get("fallback_render_model")
        render_fallback_alias = cfg.get("fallback_render_model_id")
        if isinstance(render_fallback, str) and render_fallback.strip():
            ensure_model(
                render_fallback,
                tier_name,
                "render_fallback",
                cfg,
                extra_aliases=[render_fallback_alias] if isinstance(render_fallback_alias, str) else None,
            )

        for rcand in cfg.get("render_model_candidates") or []:
            if isinstance(rcand, str) and rcand.strip():
                ensure_model(rcand, tier_name, "candidate", cfg)

        default_config = {
            k: v for k, v in cfg.items() if k not in ("primary", "fallback", "purpose")
        }
        tier_rows.append({
            "alias_name": tier_name,
            "primary_model_id": primary_id,
            "fallback_model_id": fallback_id,
            "routing_version": routing_version,
            "purpose": cfg.get("purpose"),
            "default_config_json": default_config,
            "thinking_config": cfg.get("thinking"),
        })

    # Always ensure Fish Audio primary/fallback TTS models are registered even if not referenced directly in fields.
    ensure_model("s2.1-pro", "tts_tier", "render_primary", tiers_map.get("tts_tier"), extra_aliases=["fish-audio-s2.1-pro"])
    ensure_model("drama-3", "tts_tier", "render_fallback", tiers_map.get("tts_tier"), extra_aliases=["fish-audio-drama-3"])

    # Also register any legacy model_id if a field explicitly supplies one (not required in v3.0).
    referenced_providers: Set[str] = {rec["provider_id"] for rec in models_by_id.values()}
    for field in fields:
        ec = field.get("execution_config") or {}
        mid = ec.get("model_id")
        tier = ec.get("capability_tier") or ec.get("model_alias")
        if mid:
            ensure_model(str(mid), str(tier) if tier else None, "referenced", None)
            referenced_providers.add(models_by_id[str(mid)]["provider_id"])
        raw_provider = ec.get("provider_id")
        if raw_provider:
            referenced_providers.add(str(raw_provider))

    provider_rows: List[Dict[str, Any]] = []
    for pid in sorted(referenced_providers):
        meta = PROVIDER_CATALOG.get(
            pid,
            {"display_name": pid.replace("_", " ").title(), "auth_type": "api_key", "rate_limit_rpm": 60},
        )
        provider_rows.append({
            "id": pid,
            "display_name": meta["display_name"],
            "auth_type": meta["auth_type"],
            "is_active": True,
            "rate_limit_rpm": meta["rate_limit_rpm"],
        })

    model_rows = [models_by_id[k] for k in sorted(models_by_id.keys())]
    return provider_rows, model_rows, tier_rows


def validate_dataset(
    routing_cfg: Dict[str, Any],
    provider_rows: List[Dict[str, Any]],
    model_rows: List[Dict[str, Any]],
    tier_rows: List[Dict[str, Any]],
    validation_rules: List[Dict[str, Any]],
    templates: List[Dict[str, Any]],
    fields: List[Dict[str, Any]],
) -> Dict[str, Any]:
    errors: List[str] = []

    provider_ids = {p["id"] for p in provider_rows}
    model_ids = {m["id"] for m in model_rows}
    tier_names = {t["alias_name"] for t in tier_rows}
    legacy_aliases = routing_cfg.get("tier_aliases") or {}
    council_presets = routing_cfg.get("council_mix_presets") or {}
    preset_names = set(council_presets.keys())

    # Verify Fish Audio provider + s2.1-pro + drama-3 are registered
    if "fish_audio" not in provider_ids:
        errors.append("provider_registry missing required 'fish_audio' provider")
    for required_tts_model in ("s2.1-pro", "drama-3"):
        if required_tts_model not in model_ids:
            errors.append(f"model_registry missing required Fish Audio model '{required_tts_model}'")

    for m in model_rows:
        if len(m["id"]) > 50:
            errors.append(f"model_registry.id exceeds 50 chars: {m['id']}")
        if m["provider_id"] not in provider_ids:
            errors.append(f"model_registry '{m['id']}' references unknown provider '{m['provider_id']}'")
        if m["modality"] not in ALLOWED_REGISTRY_MODALITIES:
            errors.append(f"model_registry '{m['id']}' invalid modality '{m['modality']}'")

    for t in tier_rows:
        validate_thinking_config(t.get("thinking_config"), f"tier '{t['alias_name']}'", errors)

    # Verify council_mix_presets bind strictly to abstract capability_tier (zero hardcoded models)
    for preset_name, preset in council_presets.items():
        if not isinstance(preset, dict):
            errors.append(f"council_mix_presets '{preset_name}' must be an object")
            continue
        for forbidden_key in ("model_id", "primary_model", "fallback_model", "synthesis_model"):
            if forbidden_key in preset:
                errors.append(f"council_mix_presets '{preset_name}' must not hardcode '{forbidden_key}'")
        stier = preset.get("synthesis_tier")
        if stier and stier not in tier_names:
            errors.append(f"council_mix_presets '{preset_name}' unknown synthesis_tier '{stier}'")
        for p_idx, part in enumerate(preset.get("participants") or []):
            if not isinstance(part, dict):
                errors.append(f"council_mix_presets '{preset_name}' participant[{p_idx}] must be an object")
                continue
            for forbidden_key in ("model_id", "primary_model", "fallback_model"):
                if forbidden_key in part:
                    errors.append(
                        f"council_mix_presets '{preset_name}' participant[{p_idx}] must not hardcode '{forbidden_key}'"
                    )
            ctier = part.get("capability_tier")
            if not ctier or ctier not in tier_names:
                errors.append(
                    f"council_mix_presets '{preset_name}' participant[{p_idx}] unknown capability_tier '{ctier}'"
                )
            validate_thinking_config(
                part.get("thinking"),
                f"council_mix_presets '{preset_name}' participant[{p_idx}]",
                errors,
            )

    seen_rule_ids: Set[str] = set()
    for idx, rule in enumerate(validation_rules):
        rid = rule.get("rule_id")
        if not rid or not isinstance(rid, str):
            errors.append(f"validation_rules[{idx}] missing rule_id")
            continue
        if rid in seen_rule_ids:
            errors.append(f"Duplicate validation rule_id: {rid}")
        seen_rule_ids.add(rid)
        if len(rid) > 100:
            errors.append(f"validation rule_id > 100 chars: {rid}")
        rname = rule.get("rule_name")
        if not rname or len(str(rname)) > 100:
            errors.append(f"validation rule '{rid}' invalid rule_name length")
        rtype = rule.get("rule_type")
        if rtype not in ALLOWED_RULE_TYPES:
            errors.append(f"validation rule '{rid}' invalid rule_type '{rtype}'")
        sev = rule.get("severity", "error")
        if sev not in ALLOWED_SEVERITIES:
            errors.append(f"validation rule '{rid}' invalid severity '{sev}'")

    seen_field_ids: Set[str] = set()
    active_field_ids: Set[str] = set()
    retired_field_ids: List[str] = []
    mode_counts: Dict[str, int] = {}
    active_mode_counts: Dict[str, int] = {}
    active_tier_counts: Dict[str, int] = {}
    active_render_tier_counts: Dict[str, int] = {}
    thinking_enabled_count = 0
    thinking_disabled_count = 0
    reasoning_effort_counts: Dict[str, int] = {}
    langfuse_active_enabled_count = 0
    langfuse_retired_enabled_count = 0
    langfuse_obs_type_counts: Dict[str, int] = {}
    council_enabled_field_ids: List[str] = []
    council_escalation_eligible_ids: List[str] = []
    hardcoded_model_id_count = 0
    active_json_schema_count = 0
    active_value_json_schema_count = 0
    active_scalar_value_schema_count = 0

    for idx, field in enumerate(fields):
        fid = field.get("field_id")
        if not fid or not isinstance(fid, str):
            errors.append(f"field_library[{idx}] missing field_id")
            continue
        if fid in seen_field_ids:
            errors.append(f"Duplicate field_id in field_library_v2.json: {fid}")
        seen_field_ids.add(fid)

        is_active = bool(field.get("is_active", True))
        if is_active:
            active_field_ids.add(fid)
        else:
            retired_field_ids.append(fid)

        fmode = field.get("field_mode")
        if fmode not in ALLOWED_FIELD_MODES:
            errors.append(f"field '{fid}' invalid field_mode '{fmode}' (allowed: {sorted(ALLOWED_FIELD_MODES)})")
        else:
            mode_counts[fmode] = mode_counts.get(fmode, 0) + 1
            if is_active:
                active_mode_counts[fmode] = active_mode_counts.get(fmode, 0) + 1

        otype = field.get("output_type")
        if otype not in ALLOWED_OUTPUT_TYPES:
            errors.append(f"field '{fid}' invalid output_type '{otype}'")

        if is_active:
            jschema = field.get("json_schema")
            vschema = field.get("value_json_schema") or (field.get("output_contract") or {}).get("value_json_schema")
            if isinstance(vschema, dict) and vschema.get("type"):
                active_value_json_schema_count += 1
            else:
                errors.append(f"active field '{fid}' missing valid value_json_schema")
            if otype == "json":
                if (
                    isinstance(jschema, dict)
                    and jschema.get("type") == "object"
                    and isinstance(jschema.get("required"), list)
                    and len(jschema["required"]) > 0
                    and isinstance(jschema.get("properties"), dict)
                    and len(jschema["properties"]) > 0
                ):
                    active_json_schema_count += 1
                else:
                    errors.append(f"active JSON field '{fid}' missing non-empty required/properties in json_schema")
            else:
                if jschema is not None:
                    errors.append(f"active scalar field '{fid}' ({otype}) must keep json_schema=None")
                elif isinstance(vschema, dict) and vschema.get("type") == "string":
                    active_scalar_value_schema_count += 1

        if not isinstance(field.get("waterfall_level"), int):
            errors.append(f"field '{fid}' missing integer waterfall_level")

        si = field.get("system_instruction") or {}
        if not isinstance(si.get("objective"), str) or not si.get("objective").strip():
            errors.append(f"field '{fid}' missing non-empty system_instruction.objective")

        if not isinstance(field.get("dynamic_prompt"), str) or not field.get("dynamic_prompt").strip():
            errors.append(f"field '{fid}' missing non-empty dynamic_prompt")

        ec = field.get("execution_config") or {}
        if ec.get("model_id") is not None:
            hardcoded_model_id_count += 1
            if ec["model_id"] not in model_ids:
                errors.append(f"field '{fid}' references unknown model_id '{ec['model_id']}'")

        cap_tier = ec.get("capability_tier") or ec.get("model_alias")
        resolved_tier = legacy_aliases.get(cap_tier, cap_tier) if cap_tier else None
        if not resolved_tier or resolved_tier not in tier_names:
            errors.append(f"field '{fid}' missing or unknown capability_tier '{cap_tier}'")
        elif is_active:
            active_tier_counts[resolved_tier] = active_tier_counts.get(resolved_tier, 0) + 1

        render_tier = ec.get("render_tier")
        if render_tier is not None:
            resolved_render = legacy_aliases.get(render_tier, render_tier)
            if resolved_render not in tier_names:
                errors.append(f"field '{fid}' references unknown render_tier '{render_tier}'")
            elif is_active:
                active_render_tier_counts[resolved_render] = active_render_tier_counts.get(resolved_render, 0) + 1

        temp = ec.get("temperature", 0.0)
        if temp is not None and not (0.0 <= float(temp) <= 2.0):
            errors.append(f"field '{fid}' temperature out of [0, 2]: {temp}")

        norm_thinking = validate_thinking_config(ec.get("thinking"), f"field '{fid}'", errors)
        if is_active:
            if norm_thinking["enabled"]:
                thinking_enabled_count += 1
            else:
                thinking_disabled_count += 1
            eff = norm_thinking["reasoning_effort"]
            reasoning_effort_counts[eff] = reasoning_effort_counts.get(eff, 0) + 1

        norm_langfuse = validate_langfuse_config(ec.get("langfuse"), f"field '{fid}'", errors)
        if is_active:
            if norm_langfuse["enabled"]:
                langfuse_active_enabled_count += 1
            else:
                errors.append(f"active field '{fid}' must have langfuse.enabled == true")
            obs_t = norm_langfuse["observation_type"]
            langfuse_obs_type_counts[obs_t] = langfuse_obs_type_counts.get(obs_t, 0) + 1
        elif norm_langfuse["enabled"]:
            langfuse_retired_enabled_count += 1

        norm_council = validate_council_deliberation_config(
            ec.get("council_deliberation"),
            f"field '{fid}'",
            tier_names,
            preset_names,
            errors,
        )
        if is_active:
            if norm_council["enabled"]:
                council_enabled_field_ids.append(fid)
            if norm_council.get("escalation_eligible"):
                council_escalation_eligible_ids.append(fid)

        empty_beh = field.get("dp_empty_value_behavior", "fail")
        if empty_beh not in ALLOWED_EMPTY_BEHAVIORS:
            errors.append(f"field '{fid}' invalid dp_empty_value_behavior '{empty_beh}'")

        for rid in field.get("validation_rule_ids") or []:
            if rid not in seen_rule_ids:
                errors.append(f"field '{fid}' references unknown validation_rule_id '{rid}'")
        for rid in field.get("hard_fail_rule_ids") or []:
            if rid not in seen_rule_ids:
                errors.append(f"field '{fid}' references unknown hard_fail_rule_id '{rid}'")

    # Verify active field dependencies reference active fields
    missing_deps: List[Tuple[str, str]] = []
    for field in fields:
        if not field.get("is_active", True):
            continue
        fid = field["field_id"]
        for dep in field.get("depends_on") or []:
            if dep not in active_field_ids:
                missing_deps.append((fid, dep))
    if missing_deps:
        errors.append(f"Active fields have missing/inactive dependencies: {missing_deps[:10]}")

    seen_template_keys: Set[str] = set()
    template_field_counts: Dict[str, int] = {}
    for idx, tmpl in enumerate(templates):
        tkey = tmpl.get("template_key")
        if not tkey or not isinstance(tkey, str):
            errors.append(f"content_type_templates[{idx}] missing template_key")
            continue
        if tkey in seen_template_keys:
            errors.append(f"Duplicate template_key: {tkey}")
        seen_template_keys.add(tkey)
        tname = tmpl.get("template_name")
        if not tname or len(str(tname)) > 200:
            errors.append(f"template '{tkey}' invalid template_name")
        twc = tmpl.get("target_word_count")
        if twc is not None and len(str(twc)) > 40:
            errors.append(f"template '{tkey}' target_word_count exceeds 40 chars: {twc}")
        dfids = tmpl.get("default_field_ids") or []
        template_field_counts[tkey] = len(dfids)
        missing_in_tmpl = [fid for fid in dfids if fid not in active_field_ids]
        if missing_in_tmpl:
            errors.append(f"template '{tkey}' references inactive/missing field_ids: {missing_in_tmpl[:10]}")

    if errors:
        joined = "\n  - ".join(errors)
        raise LoaderValidationError(f"Validation failed with {len(errors)} error(s):\n  - {joined}")

    return {
        "architecture_version": str(routing_cfg.get("architecture_version") or "3.0"),
        "providers": len(provider_rows),
        "provider_ids": [p["id"] for p in provider_rows],
        "models": len(model_rows),
        "model_routing_aliases": len(tier_rows),
        "validation_rules": len(validation_rules),
        "content_type_templates": len(templates),
        "field_library_total": len(fields),
        "field_library_active": len(active_field_ids),
        "field_library_retired": len(retired_field_ids),
        "hardcoded_model_ids_in_fields": hardcoded_model_id_count,
        "schema_coverage": {
            "active_value_json_schemas": active_value_json_schema_count,
            "active_json_object_schemas": active_json_schema_count,
            "active_scalar_value_schemas": active_scalar_value_schema_count,
        },
        "active_field_modes": dict(sorted(active_mode_counts.items())),
        "all_field_modes": dict(sorted(mode_counts.items())),
        "active_capability_tiers": dict(sorted(active_tier_counts.items())),
        "active_render_tiers": dict(sorted(active_render_tier_counts.items())),
        "active_thinking_summary": {
            "enabled": thinking_enabled_count,
            "disabled": thinking_disabled_count,
            "reasoning_effort": dict(sorted(reasoning_effort_counts.items())),
        },
        "langfuse_summary": {
            "active_enabled": langfuse_active_enabled_count,
            "retired_enabled": langfuse_retired_enabled_count,
            "active_observation_types": dict(sorted(langfuse_obs_type_counts.items())),
        },
        "council_deliberation_summary": {
            "always_enabled_active": len(council_enabled_field_ids),
            "escalation_eligible_active": len(council_escalation_eligible_ids),
            "escalation_eligible_field_ids": council_escalation_eligible_ids,
        },
        "template_field_counts": template_field_counts,
    }


def generate_seed_sql(
    routing_cfg: Dict[str, Any],
    provider_rows: List[Dict[str, Any]],
    model_rows: List[Dict[str, Any]],
    tier_rows: List[Dict[str, Any]],
    validation_rules: List[Dict[str, Any]],
    templates: List[Dict[str, Any]],
    fields: List[Dict[str, Any]],
) -> Tuple[str, int]:
    """Generate deterministic, idempotent PostgreSQL UPSERT SQL for Enterprise Waterfall v3.0."""
    arch_ver = str(routing_cfg.get("architecture_version") or "3.0")
    legacy_aliases = routing_cfg.get("tier_aliases") or {}

    lines: List[str] = [
        f"-- Enterprise Waterfall v{arch_ver} Idempotent Seed Migration (generated by scripts/load_enterprise_v2_to_pg.py)",
        "-- Requires: packages/db/schema.sql and packages/db/migrations/002_enterprise_v2_schema.sql",
        "-- Safe to execute repeatedly: additive v3 column/constraint guards + deterministic ON CONFLICT DO UPDATE.",
        "-- Decoupled architecture: field_library binds strictly to capability_tier/render_tier (model_id = NULL);",
        "-- concrete runtime models (GLM-5.4/5.3, Dola, Wan, Qwen, HappyHorse, Fish Audio s2.1-pro/drama-3, python_stdlib_tool)",
        "-- live exclusively in provider_registry, model_registry, and model_routing_aliases.",
        "",
        "BEGIN;",
        "SET LOCAL standard_conforming_strings = on;",
        "",
        "-- ===========================================================================",
        "-- 0. Idempotent v3.0 additive column & CHECK constraint compatibility guards",
        "-- ===========================================================================",
        "ALTER TABLE field_library ADD COLUMN IF NOT EXISTS capability_tier VARCHAR(64);",
        "ALTER TABLE field_library ADD COLUMN IF NOT EXISTS render_tier VARCHAR(64);",
        "ALTER TABLE field_library ADD COLUMN IF NOT EXISTS value_json_schema JSONB;",
        "CREATE INDEX IF NOT EXISTS idx_field_library_capability_tier",
        "  ON field_library(capability_tier) WHERE valid_to IS NULL;",
        "",
        "DO $$",
        "DECLARE",
        "  v_conname TEXT;",
        "BEGIN",
        "  FOR v_conname IN",
        "    SELECT c.conname",
        "    FROM pg_constraint c",
        "    JOIN pg_class t ON t.oid = c.conrelid",
        "    JOIN pg_namespace n ON n.oid = t.relnamespace",
        "    WHERE t.relname = 'field_library'",
        "      AND n.nspname = current_schema()",
        "      AND c.contype = 'c'",
        "      AND pg_get_constraintdef(c.oid) ILIKE '%field_mode%'",
        "  LOOP",
        "    EXECUTE format('ALTER TABLE %I.%I DROP CONSTRAINT %I', current_schema(), 'field_library', v_conname);",
        "  END LOOP;",
        "  ALTER TABLE field_library",
        "    ADD CONSTRAINT chk_field_library_field_mode",
        "    CHECK (field_mode IN (",
        "      'input', 'research', 'derived', 'generated',",
        "      'media', 'validation', 'audit', 'content', 'deterministic_tool'",
        "    ));",
        "END $$;",
        "",
        "DO $$",
        "DECLARE",
        "  v_conname TEXT;",
        "BEGIN",
        "  FOR v_conname IN",
        "    SELECT c.conname",
        "    FROM pg_constraint c",
        "    JOIN pg_class t ON t.oid = c.conrelid",
        "    JOIN pg_namespace n ON n.oid = t.relnamespace",
        "    WHERE t.relname = 'validation_rules_registry'",
        "      AND n.nspname = current_schema()",
        "      AND c.contype = 'c'",
        "      AND pg_get_constraintdef(c.oid) ILIKE '%rule_type%'",
        "  LOOP",
        "    EXECUTE format('ALTER TABLE %I.%I DROP CONSTRAINT %I', current_schema(), 'validation_rules_registry', v_conname);",
        "  END LOOP;",
        "  ALTER TABLE validation_rules_registry",
        "    ADD CONSTRAINT chk_validation_rules_rule_type",
        "    CHECK (rule_type IN (",
        "      'word_count_min', 'word_count_range', 'max_length',",
        "      'regex_match', 'json_valid', 'json_enum', 'list_min_len', 'list_len_range',",
        "      'forbidden_terms_absent', 'llm_judge_factual',",
        "      'custom', 'required_contains'",
        "    ));",
        "END $$;",
        "",
        "-- ===========================================================================",
        f"-- 1. provider_registry ({len(provider_rows)} providers)",
        "-- ===========================================================================",
    ]
    stmt_count = 0

    for p in provider_rows:
        stmt_count += 1
        lines.append(
            "INSERT INTO provider_registry (id, display_name, auth_type, is_active, rate_limit_rpm)\n"
            f"VALUES ({sql_str(p['id'])}, {sql_str(p['display_name'])}, {sql_str(p['auth_type'])}, "
            f"{sql_bool(p['is_active'])}, {sql_int(p['rate_limit_rpm'])})\n"
            "ON CONFLICT (id) DO UPDATE SET\n"
            "  display_name = EXCLUDED.display_name,\n"
            "  auth_type = EXCLUDED.auth_type,\n"
            "  is_active = EXCLUDED.is_active,\n"
            "  rate_limit_rpm = EXCLUDED.rate_limit_rpm;"
        )

    lines.extend([
        "",
        "-- ===========================================================================",
        f"-- 2. model_registry ({len(model_rows)} models)",
        "-- ===========================================================================",
    ])
    for m in model_rows:
        stmt_count += 1
        caps: Dict[str, Any] = {
            "architecture_version": arch_ver,
            "routing_version": m["routing_version"],
            "primary_for_tiers": sorted(m["primary_for_tiers"]),
            "fallback_for_tiers": sorted(m["fallback_for_tiers"]),
            "render_for_tiers": sorted(m["render_for_tiers"]),
            "candidate_for_tiers": sorted(m["candidate_for_tiers"]),
            "tier_configs": m["tier_configs"],
        }
        if m["external_aliases"]:
            caps["external_aliases"] = sorted(m["external_aliases"])
        if m["id"] == "python_stdlib_tool":
            caps["execution_modality"] = "deterministic_tool"
        lines.append(
            "INSERT INTO model_registry (\n"
            "  id, provider_id, display_name, modality, max_output_tokens,\n"
            "  is_deprecated, is_allowed, capabilities, alias_name, routing_version\n"
            ") VALUES (\n"
            f"  {sql_str(m['id'])}, {sql_str(m['provider_id'])}, {sql_str(m['display_name'])}, "
            f"{sql_str(m['modality'])}, {sql_int(m['max_output_tokens'])},\n"
            f"  false, true, {sql_jsonb(caps)}, {sql_str(m['alias_name'])}, {sql_str(m['routing_version'])}\n"
            ")\n"
            "ON CONFLICT (id) DO UPDATE SET\n"
            "  provider_id = EXCLUDED.provider_id,\n"
            "  display_name = EXCLUDED.display_name,\n"
            "  modality = EXCLUDED.modality,\n"
            "  max_output_tokens = COALESCE(EXCLUDED.max_output_tokens, model_registry.max_output_tokens),\n"
            "  is_deprecated = EXCLUDED.is_deprecated,\n"
            "  is_allowed = EXCLUDED.is_allowed,\n"
            "  capabilities = COALESCE(model_registry.capabilities, '{}'::jsonb) || EXCLUDED.capabilities,\n"
            "  alias_name = EXCLUDED.alias_name,\n"
            "  routing_version = EXCLUDED.routing_version;"
        )

    lines.extend([
        "",
        "-- ===========================================================================",
        f"-- 3. model_routing_aliases ({len(tier_rows)} capability & render tiers)",
        "-- ===========================================================================",
    ])
    for t in tier_rows:
        stmt_count += 1
        tier_thinking = t.get("thinking_config") or {
            "enabled": False,
            "budget_tokens": 0,
            "reasoning_effort": "none",
        }
        lines.append(
            "INSERT INTO model_routing_aliases (\n"
            "  alias_name, primary_model_id, fallback_model_id, routing_version,\n"
            "  purpose, default_config_json, thinking_config, is_active, updated_at\n"
            ") VALUES (\n"
            f"  {sql_str(t['alias_name'])}, {sql_str(t['primary_model_id'])}, "
            f"{sql_str(t['fallback_model_id'])}, {sql_str(t['routing_version'])},\n"
            f"  {sql_str(t['purpose'])}, {sql_jsonb(t['default_config_json'])}, "
            f"{sql_jsonb(tier_thinking)}, true, CURRENT_TIMESTAMP\n"
            ")\n"
            "ON CONFLICT (alias_name) DO UPDATE SET\n"
            "  primary_model_id = EXCLUDED.primary_model_id,\n"
            "  fallback_model_id = EXCLUDED.fallback_model_id,\n"
            "  routing_version = EXCLUDED.routing_version,\n"
            "  purpose = EXCLUDED.purpose,\n"
            "  default_config_json = EXCLUDED.default_config_json,\n"
            "  thinking_config = EXCLUDED.thinking_config,\n"
            "  is_active = EXCLUDED.is_active,\n"
            "  updated_at = CURRENT_TIMESTAMP;"
        )

    lines.extend([
        "",
        "-- ===========================================================================",
        f"-- 4. validation_rules_registry ({len(validation_rules)} rules)",
        "-- ===========================================================================",
    ])
    for rule in validation_rules:
        stmt_count += 1
        err_msg = rule.get("error_message") or f"Validation failed: {rule['rule_name']}"
        lines.append(
            "INSERT INTO validation_rules_registry (\n"
            "  rule_id, rule_name, rule_type, rule_config_json, severity, error_message, is_active\n"
            ") VALUES (\n"
            f"  {sql_str(rule['rule_id'])}, {sql_str(rule['rule_name'])}, {sql_str(rule['rule_type'])},\n"
            f"  {sql_jsonb(rule.get('rule_config_json') or {})}, {sql_str(rule.get('severity', 'error'))}, "
            f"{sql_str(str(err_msg)[:255])}, {sql_bool(bool(rule.get('is_active', True)))}\n"
            ")\n"
            "ON CONFLICT (rule_id) DO UPDATE SET\n"
            "  rule_name = EXCLUDED.rule_name,\n"
            "  rule_type = EXCLUDED.rule_type,\n"
            "  rule_config_json = EXCLUDED.rule_config_json,\n"
            "  severity = EXCLUDED.severity,\n"
            "  error_message = EXCLUDED.error_message,\n"
            "  is_active = EXCLUDED.is_active;"
        )

    lines.extend([
        "",
        "-- ===========================================================================",
        f"-- 5. content_type_templates ({len(templates)} templates)",
        "-- ===========================================================================",
    ])
    for tmpl in templates:
        stmt_count += 1
        tkey = tmpl["template_key"]
        entity_type = tmpl.get("entity_type") or TEMPLATE_ENTITY_TYPE_MAP.get(tkey, tkey)
        default_ctx = tmpl.get("default_runtime_context") or {
            "site_base_url": "https://example.com",
            "enterprise_version": f"v{arch_ver}",
        }
        compile_cfg = tmpl.get("compile_config_json") or {
            "include_graph": True,
            "emit_manifest": True,
            "enterprise_version": f"v{arch_ver}",
            "target_word_count": tmpl.get("target_word_count"),
        }
        lines.append(
            "INSERT INTO content_type_templates (\n"
            "  template_key, template_name, description, entity_type,\n"
            "  default_runtime_context, default_field_ids, compile_config_json,\n"
            "  target_word_count, is_active, updated_at\n"
            ") VALUES (\n"
            f"  {sql_str(tkey)}, {sql_str(tmpl['template_name'])}, {sql_str(tmpl.get('description'))}, "
            f"{sql_str(entity_type)},\n"
            f"  {sql_jsonb(default_ctx)}, {sql_text_array(tmpl.get('default_field_ids'))}, "
            f"{sql_jsonb(compile_cfg)},\n"
            f"  {sql_str(tmpl.get('target_word_count'))}, {sql_bool(bool(tmpl.get('is_active', True)))}, "
            "CURRENT_TIMESTAMP\n"
            ")\n"
            "ON CONFLICT (template_key) DO UPDATE SET\n"
            "  template_name = EXCLUDED.template_name,\n"
            "  description = EXCLUDED.description,\n"
            "  entity_type = EXCLUDED.entity_type,\n"
            "  default_runtime_context = EXCLUDED.default_runtime_context,\n"
            "  default_field_ids = EXCLUDED.default_field_ids,\n"
            "  compile_config_json = EXCLUDED.compile_config_json,\n"
            "  target_word_count = EXCLUDED.target_word_count,\n"
            "  is_active = EXCLUDED.is_active,\n"
            "  updated_at = CURRENT_TIMESTAMP;"
        )

    active_cnt = sum(1 for f in fields if f.get("is_active", True))
    retired_cnt = len(fields) - active_cnt
    lines.extend([
        "",
        "-- ===========================================================================",
        f"-- 6. field_library ({len(fields)} fields: {active_cnt} active, {retired_cnt} retired; partial unique index ON CONFLICT (field_id) WHERE valid_to IS NULL)",
        "-- ===========================================================================",
    ])

    for field in fields:
        stmt_count += 1
        si = field.get("system_instruction") or {}
        ec = field.get("execution_config") or {}

        raw_tier = ec.get("capability_tier") or ec.get("model_alias")
        capability_tier = legacy_aliases.get(raw_tier, raw_tier) if raw_tier else None
        raw_render_tier = ec.get("render_tier")
        render_tier = legacy_aliases.get(raw_render_tier, raw_render_tier) if raw_render_tier else None

        # Decoupled v3: field_library binds to capability_tier / render_tier, NOT concrete model_id / provider_id.
        model_id = ec.get("model_id")
        provider_id = ec.get("provider_id")
        if model_id and not provider_id:
            provider_id = infer_provider_from_model(str(model_id))

        modality = ec.get("modality") or infer_field_modality(capability_tier, render_tier)
        temperature = ec.get("temperature", 0.0)
        max_tokens = ec.get("max_tokens", 0)
        thinking = ec.get("thinking") or {
            "enabled": False,
            "budget_tokens": 0,
            "reasoning_effort": "none",
        }
        thinking_enabled = bool(thinking.get("enabled", False))
        thinking_budget_tokens = int(thinking.get("budget_tokens", 0))
        reasoning_effort = str(thinking.get("reasoning_effort", "none"))
        langfuse = ec.get("langfuse") or {}
        council = ec.get("council_deliberation") or {
            "enabled": False,
            "trigger_mode": "escalation_only",
            "escalation_eligible": False,
        }
        council_enabled = bool(council.get("enabled", False))
        value_json_schema = field.get("value_json_schema") or (field.get("output_contract") or {}).get(
            "value_json_schema"
        )

        lines.append(
            "INSERT INTO field_library (\n"
            "  field_id, valid_to, field_name, section, field_mode, waterfall_level,\n"
            "  depends_on, outputs_to,\n"
            "  si_objective, si_must_do, si_must_not_do, si_decision_rules,\n"
            "  si_quality_requirements, si_failure_conditions,\n"
            "  dp_template, dp_required_vars, dp_optional_vars, dp_empty_value_behavior,\n"
            "  provider_id, model_id, model_alias, capability_tier, render_tier,\n"
            "  modality, temperature, max_tokens,\n"
            "  thinking_config, thinking_enabled, thinking_budget_tokens, reasoning_effort,\n"
            "  langfuse_config, council_deliberation_config, council_deliberation_enabled,\n"
            "  execution_policy, validation_rule_ids, hard_fail_rule_ids,\n"
            "  output_type, json_schema, value_json_schema, content_types, deprecation_note,\n"
            "  is_active, created_by, updated_at\n"
            ") VALUES (\n"
            f"  {sql_str(field['field_id'])}, NULL, {sql_str(field.get('field_name'))}, "
            f"{sql_str(field.get('section'))}, {sql_str(field['field_mode'])}, "
            f"{sql_int(field['waterfall_level'])},\n"
            f"  {sql_text_array(field.get('depends_on'))}, {sql_text_array(field.get('outputs_to'))},\n"
            f"  {sql_str(si.get('objective', ''))}, {sql_text_array(si.get('must_do'))}, "
            f"{sql_text_array(si.get('must_not_do'))}, {sql_jsonb(si.get('decision_rules') or {})},\n"
            f"  {sql_text_array(si.get('quality_requirements'))}, {sql_text_array(si.get('failure_conditions'))},\n"
            f"  {sql_str(field.get('dynamic_prompt', ''))}, {sql_text_array(field.get('dp_required_vars'))}, "
            f"{sql_text_array(field.get('dp_optional_vars'))}, "
            f"{sql_str(field.get('dp_empty_value_behavior') or 'fail')},\n"
            f"  {sql_str(provider_id)}, {sql_str(model_id)}, {sql_str(capability_tier)}, "
            f"{sql_str(capability_tier)}, {sql_str(render_tier)},\n"
            f"  {sql_str(modality)}, {sql_num(temperature, 2)}, {sql_int(max_tokens)},\n"
            f"  {sql_jsonb(thinking)}, {sql_bool(thinking_enabled)}, "
            f"{sql_int(thinking_budget_tokens)}, {sql_str(reasoning_effort)},\n"
            f"  {sql_jsonb(langfuse)}, {sql_jsonb(council)}, {sql_bool(council_enabled)},\n"
            f"  {sql_str(field.get('execution_policy') or 'run_once')}, "
            f"{sql_text_array(field.get('validation_rule_ids'))}, "
            f"{sql_text_array(field.get('hard_fail_rule_ids'))},\n"
            f"  {sql_str(field.get('output_type') or 'string')}, "
            f"{sql_jsonb(field.get('json_schema'), allow_null=True)}, "
            f"{sql_jsonb(value_json_schema, allow_null=True)}, "
            f"{sql_text_array(field.get('content_types'))}, {sql_str(field.get('deprecation_note'))},\n"
            f"  {sql_bool(bool(field.get('is_active', True)))}, 'load_enterprise_v2_to_pg', CURRENT_TIMESTAMP\n"
            ")\n"
            "ON CONFLICT (field_id) WHERE valid_to IS NULL\n"
            "DO UPDATE SET\n"
            "  field_name = EXCLUDED.field_name,\n"
            "  section = EXCLUDED.section,\n"
            "  field_mode = EXCLUDED.field_mode,\n"
            "  waterfall_level = EXCLUDED.waterfall_level,\n"
            "  depends_on = EXCLUDED.depends_on,\n"
            "  outputs_to = EXCLUDED.outputs_to,\n"
            "  si_objective = EXCLUDED.si_objective,\n"
            "  si_must_do = EXCLUDED.si_must_do,\n"
            "  si_must_not_do = EXCLUDED.si_must_not_do,\n"
            "  si_decision_rules = EXCLUDED.si_decision_rules,\n"
            "  si_quality_requirements = EXCLUDED.si_quality_requirements,\n"
            "  si_failure_conditions = EXCLUDED.si_failure_conditions,\n"
            "  dp_template = EXCLUDED.dp_template,\n"
            "  dp_required_vars = EXCLUDED.dp_required_vars,\n"
            "  dp_optional_vars = EXCLUDED.dp_optional_vars,\n"
            "  dp_empty_value_behavior = EXCLUDED.dp_empty_value_behavior,\n"
            "  provider_id = EXCLUDED.provider_id,\n"
            "  model_id = EXCLUDED.model_id,\n"
            "  model_alias = EXCLUDED.model_alias,\n"
            "  capability_tier = EXCLUDED.capability_tier,\n"
            "  render_tier = EXCLUDED.render_tier,\n"
            "  modality = EXCLUDED.modality,\n"
            "  temperature = EXCLUDED.temperature,\n"
            "  max_tokens = EXCLUDED.max_tokens,\n"
            "  thinking_config = EXCLUDED.thinking_config,\n"
            "  thinking_enabled = EXCLUDED.thinking_enabled,\n"
            "  thinking_budget_tokens = EXCLUDED.thinking_budget_tokens,\n"
            "  reasoning_effort = EXCLUDED.reasoning_effort,\n"
            "  langfuse_config = EXCLUDED.langfuse_config,\n"
            "  council_deliberation_config = EXCLUDED.council_deliberation_config,\n"
            "  council_deliberation_enabled = EXCLUDED.council_deliberation_enabled,\n"
            "  execution_policy = EXCLUDED.execution_policy,\n"
            "  validation_rule_ids = EXCLUDED.validation_rule_ids,\n"
            "  hard_fail_rule_ids = EXCLUDED.hard_fail_rule_ids,\n"
            "  output_type = EXCLUDED.output_type,\n"
            "  json_schema = EXCLUDED.json_schema,\n"
            "  value_json_schema = EXCLUDED.value_json_schema,\n"
            "  content_types = EXCLUDED.content_types,\n"
            "  deprecation_note = EXCLUDED.deprecation_note,\n"
            "  is_active = EXCLUDED.is_active,\n"
            "  created_by = EXCLUDED.created_by,\n"
            "  updated_at = CURRENT_TIMESTAMP;"
        )

    lines.extend(["", "COMMIT;", ""])
    return "\n".join(lines), stmt_count


def apply_sql_to_postgres(
    sql_text: str,
    database_url: str,
    schema_migration_path: Optional[Path] = None,
) -> None:
    """Apply schema migration (optional) and seed SQL using psycopg (v3) or psycopg2."""
    driver = None
    try:
        import psycopg  # type: ignore

        driver = psycopg
    except ImportError:
        try:
            import psycopg2  # type: ignore

            driver = psycopg2
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL driver not installed. Install 'psycopg[binary]' (or 'psycopg2-binary') before running --apply."
            ) from exc

    base_schema_path = PROJECT_ROOT / "packages" / "db" / "schema.sql"
    base_schema_sql: Optional[str] = None
    if schema_migration_path is not None and base_schema_path.is_file():
        base_schema_sql = base_schema_path.read_text(encoding="utf-8")

    schema_sql: Optional[str] = None
    if schema_migration_path is not None and schema_migration_path.is_file():
        schema_sql = schema_migration_path.read_text(encoding="utf-8")

    mig_003_path = PROJECT_ROOT / "packages" / "db" / "migrations" / "003_excel_batch_and_skeleton_evolution.sql"
    mig_003_sql: Optional[str] = None
    if schema_migration_path is not None and mig_003_path.is_file():
        mig_003_sql = mig_003_path.read_text(encoding="utf-8")

    conn = driver.connect(database_url)
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            if base_schema_sql:
                cur.execute(base_schema_sql)
            if schema_sql:
                cur.execute(schema_sql)
            cur.execute(sql_text)
            if mig_003_sql:
                cur.execute(mig_003_sql)
    finally:
        conn.close()


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and load Enterprise Waterfall v3.0 data into PostgreSQL.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"Directory containing Enterprise v2/v3 JSON files (default: {DEFAULT_DATA_DIR})",
    )
    parser.add_argument(
        "--schema-migration",
        type=Path,
        default=DEFAULT_SCHEMA_MIGRATION,
        help=f"Path to 002_enterprise_v2_schema.sql applied before seed when --apply is used (default: {DEFAULT_SCHEMA_MIGRATION})",
    )
    parser.add_argument(
        "--skip-schema-migration",
        action="store_true",
        help="With --apply, skip applying 002_enterprise_v2_schema.sql first.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate all datasets and build SQL in memory without writing files or touching PostgreSQL.",
    )
    parser.add_argument(
        "--emit-sql",
        type=Path,
        default=None,
        help="Write idempotent PostgreSQL UPSERT script to the specified file path.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply schema migration and seed SQL directly to PostgreSQL via DATABASE_URL.",
    )
    parser.add_argument(
        "--database-url",
        type=str,
        default=None,
        help="PostgreSQL connection string (overrides DATABASE_URL env var; used only with --apply).",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)

    if not args.dry_run and args.emit_sql is None and not args.apply:
        args.dry_run = True

    data_dir: Path = args.data_dir.resolve()
    try:
        routing_cfg = load_json_file(data_dir / "model_routing_config_v2.json")
        validation_rules = load_json_file(data_dir / "validation_rules_registry_v2.json")
        templates = load_json_file(data_dir / "content_type_templates_v2.json")
        fields = load_json_file(data_dir / "field_library_v2.json")

        if not isinstance(validation_rules, list):
            raise LoaderValidationError("validation_rules_registry_v2.json must be a JSON array")
        if not isinstance(templates, list):
            raise LoaderValidationError("content_type_templates_v2.json must be a JSON array")
        if not isinstance(fields, list):
            raise LoaderValidationError("field_library_v2.json must be a JSON array")

        provider_rows, model_rows, tier_rows = build_model_and_provider_records(routing_cfg, fields)
        summary = validate_dataset(
            routing_cfg=routing_cfg,
            provider_rows=provider_rows,
            model_rows=model_rows,
            tier_rows=tier_rows,
            validation_rules=validation_rules,
            templates=templates,
            fields=fields,
        )
        sql_text, stmt_count = generate_seed_sql(
            routing_cfg=routing_cfg,
            provider_rows=provider_rows,
            model_rows=model_rows,
            tier_rows=tier_rows,
            validation_rules=validation_rules,
            templates=templates,
            fields=fields,
        )
    except LoaderValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # pragma: no cover - defensive zero-crash guard
        print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
        return 1

    sql_bytes = sql_text.encode("utf-8")
    report: Dict[str, Any] = {
        "status": "ok",
        "mode": [],
        "data_dir": str(data_dir),
        "counts": summary,
        "sql": {
            "upsert_statements": stmt_count,
            "lines": sql_text.count("\n"),
            "bytes": len(sql_bytes),
            "sha256": hashlib.sha256(sql_bytes).hexdigest(),
        },
    }

    if args.dry_run:
        report["mode"].append("dry-run")

    if args.emit_sql is not None:
        try:
            out_path = args.emit_sql.resolve()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(sql_text, encoding="utf-8", newline="\n")
            report["mode"].append("emit-sql")
            report["emitted_sql_path"] = str(out_path)
        except OSError as exc:
            print(f"ERROR: Failed to write SQL output to {args.emit_sql}: {exc}", file=sys.stderr)
            return 1

    if args.apply:
        database_url = args.database_url or os.environ.get("DATABASE_URL")
        if not database_url:
            print(
                "ERROR: --apply requires --database-url or the DATABASE_URL environment variable.",
                file=sys.stderr,
            )
            return 1
        try:
            schema_path = None if args.skip_schema_migration else args.schema_migration.resolve()
            apply_sql_to_postgres(
                sql_text=sql_text,
                database_url=database_url,
                schema_migration_path=schema_path,
            )
            report["mode"].append("apply")
            report["applied_schema_migration"] = str(schema_path) if (schema_path and schema_path.is_file()) else None
        except Exception as exc:
            print(f"ERROR: Database apply failed: {exc}", file=sys.stderr)
            return 1

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
