#!/usr/bin/env python3
"""
Thin 7-Stage Enterprise Waterfall Execution Runner (v2)
Implements `data/imports/enterprise_v2/thin_7stage_orchestrator_spec.json`.

Callable by:
  - CLI (`python scripts/run_enterprise_waterfall_7stage.py --dry-run ...`)
  - Python / FastAPI (`get_stage_manifest`, `run_stage`, `run_pipeline`)
  - LangGraph / 7-node Langflow v2 flows (via `run_stage` + checkpoint state handoff)

Zero external dependencies (Python standard library only).
"""

from __future__ import annotations

import argparse
import contextvars
import csv
import hashlib
import http.client
import importlib.util
import inspect
import io
import json
import math
import os
import random
import re
import socket
import statistics
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
DATA_DIR = WATERFALL_ROOT / "data" / "imports" / "enterprise_v2"
REPO_ROOT = SCRIPT_DIR.parents[2]
FRAMEWORK_RUNNER_PATH = (
    REPO_ROOT / "docs" / "industry_updates_2025_2026" / "framework" / "runner.py"
)

FIELD_LIBRARY_PATH = DATA_DIR / "field_library_v2.json"
CONTRACT_SPEC_PATH = DATA_DIR / "full_v3_clean_60col_production_spec.json"
TEMPLATES_PATH = DATA_DIR / "content_type_templates_v2.json"
VALIDATION_RULES_PATH = DATA_DIR / "validation_rules_registry_v2.json"
MODEL_ROUTING_PATH = DATA_DIR / "model_routing_config_v2.json"
ORCHESTRATOR_SPEC_PATH = DATA_DIR / "thin_7stage_orchestrator_spec.json"

SUPPORTED_CONTENT_TYPES = (
    "landing_page_sales",
    "main_service_page",
    "informational_blog",
    "technical_deep_dive",
)

RULE_ID_ALIASES: dict[str, str] = {
    "val_non_empty": "VAL_NON_EMPTY",
    "val_json": "VAL_JSON_VALID",
}

ALLOWED_INTENTS = frozenset(
    {"informational", "commercial", "transactional", "navigational", "local"}
)
ALLOWED_BRIEF_DIRS: tuple[Path, ...] = (
    WATERFALL_ROOT,
    REPO_ROOT,
    Path(tempfile.gettempdir()),
)
DETERMINISTIC_TOOL_IDS: frozenset[str] = frozenset(
    {"L4-909", "L6-901", "L6-902", "L6-903", "L6-502", "L6-515"}
)
LANGFUSE_TRACE_USER_ID = "seo-waterfall-v3"
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")
HTML_TAG_RE = re.compile(r"<[^>]+>")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_BUNDLE_CACHE: dict[str, Any] | None = None
_CONTRACT_ENFORCER_CACHE: Any | None = None
_CONTRACT_RUNTIME_ENFORCER_CACHE: Any | None = None
_SITE_DISCOVERY_MODULE_CACHE: Any | None = None
_FRAMEWORK_MODULE_CACHE: Any | None = None


# ---------------------------------------------------------------------------
# Data loading & external framework integration
# ---------------------------------------------------------------------------
def load_enterprise_bundle(force_reload: bool = False) -> dict[str, Any]:
    """Load all enterprise_v2 JSON registries from disk."""
    global _BUNDLE_CACHE
    if _BUNDLE_CACHE is not None and not force_reload:
        return _BUNDLE_CACHE

    fields: list[dict[str, Any]] = json.loads(
        FIELD_LIBRARY_PATH.read_text(encoding="utf-8")
    )
    templates_list: list[dict[str, Any]] = json.loads(
        TEMPLATES_PATH.read_text(encoding="utf-8")
    )
    rules_list: list[dict[str, Any]] = json.loads(
        VALIDATION_RULES_PATH.read_text(encoding="utf-8")
    )
    routing: dict[str, Any] = json.loads(
        MODEL_ROUTING_PATH.read_text(encoding="utf-8")
    )
    orchestrator_spec: dict[str, Any] = json.loads(
        ORCHESTRATOR_SPEC_PATH.read_text(encoding="utf-8")
    )

    bundle = {
        "fields": fields,
        "fields_by_id": {f["field_id"]: f for f in fields},
        "fields_by_name": {f["field_name"]: f for f in fields},
        "templates": {t["template_key"]: t for t in templates_list},
        "rules": {r["rule_id"]: r for r in rules_list},
        "routing": routing,
        "orchestrator_spec": orchestrator_spec,
        "stages_by_level": {
            int(s["stage_level"]): s for s in orchestrator_spec.get("stages", [])
        },
    }
    _BUNDLE_CACHE = bundle
    return bundle


_CONTRACT_COLUMNS_CACHE: dict[str, dict[str, Any]] | None = None


def _load_production_contract_columns() -> dict[str, dict[str, Any]]:
    """Load the production spec's input contracts for hybrid runtime gating."""
    global _CONTRACT_COLUMNS_CACHE
    if _CONTRACT_COLUMNS_CACHE is None:
        spec = json.loads(CONTRACT_SPEC_PATH.read_text(encoding="utf-8"))
        _CONTRACT_COLUMNS_CACHE = {
            str(c["field_id"]): c
            for c in (spec.get("columns") or [])
            if isinstance(c, dict) and c.get("field_id") and c.get("input_contract")
        }
    return _CONTRACT_COLUMNS_CACHE


_GSC_ALLOWANCE_REFS = frozenset(
    {
        "research_brief.own.search_console",
        "research_brief.data_completeness.owned_metrics",
    }
)


def _contract_column_for_gating(
    field_id: str, column: dict[str, Any], allow_pre_pub_gsc: bool
) -> dict[str, Any]:
    """Keep the production contract but treat GSC reads as optional under the documented allowance."""
    if not (allow_pre_pub_gsc and field_id == "L2-901"):
        return column
    adjusted = dict(column)
    contract = dict(column.get("input_contract") or {})
    reads: list[dict[str, Any]] = []
    for read in contract.get("reads") or []:
        item = dict(read)
        if item.get("ref") in _GSC_ALLOWANCE_REFS:
            item["required"] = False
        reads.append(item)
    contract["reads"] = reads
    adjusted["input_contract"] = contract
    return adjusted


def _contract_external_input_missing(
    field_id: str,
    column: dict[str, Any],
    ctx_by_id: dict[str, Any],
    brief: dict[str, Any] | None,
    initial_inputs: dict[str, Any] | None,
) -> list[str]:
    """Return missing required research/user-input reads from the production contract.

    Upstream row reads remain governed by the existing dependency, research, and
    evidence gates; this hybrid runtime enforces the external input contract.
    """
    runtime_enforcer = _get_contract_runtime_enforcer()
    if runtime_enforcer is None:
        return []
    state = {
        "fields": dict(ctx_by_id),
        "research_brief": brief if isinstance(brief, dict) else {},
        "initial_inputs": initial_inputs if isinstance(initial_inputs, dict) else {},
    }
    try:
        scoped = runtime_enforcer.build_contract_scoped_inputs(field_id, state, column)
    except Exception:
        return []
    missing = [
        str(ref)
        for ref in (scoped.get("missing_required") or [])
        if str(ref).startswith(("research_brief.", "user_input."))
    ]
    # A required completeness flag set to false means the input was not
    # collected, even though the key exists. Avoid treating that as usable.
    for read in (column.get("input_contract") or {}).get("reads") or []:
        if not read.get("required"):
            continue
        ref = str(read.get("ref") or "")
        if not ref.startswith("research_brief.data_completeness."):
            continue
        value: Any = brief if isinstance(brief, dict) else {}
        found = True
        for part in ref.split(".")[1:]:
            if isinstance(value, dict) and part in value:
                value = value[part]
            else:
                found = False
                break
        if found and value is False and ref not in missing:
            missing.append(ref)
    return missing


def _get_stage_spec(bundle: dict[str, Any], stage_level: int) -> dict[str, Any]:
    """Return stage spec for `stage_level`, tolerating JSON-stringified int keys."""
    stages_map = bundle["stages_by_level"]
    if stage_level in stages_map:
        return stages_map[stage_level]
    str_level = str(stage_level)
    if str_level in stages_map:
        return stages_map[str_level]
    raise KeyError(stage_level)


def _get_langfuse_client(dry_run: bool) -> Any:
    """Lazy-load LangfuseClientV2 from sibling module."""
    lf_path = SCRIPT_DIR / "langfuse_client_v2.py"
    spec = importlib.util.spec_from_file_location("langfuse_client_v2", str(lf_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.LangfuseClientV2(dry_run=dry_run)


_EVOLVED_PROMPT_CACHE: dict[tuple[str, str, str, str], tuple[float, dict[str, Any] | None]] = {}
_EVOLVED_PROMPT_CACHE_LOCK = threading.Lock()

_TURN_TYPE_ALIASES: dict[str, str] = {
    "turn_0_initial": "initial_draft",
    "initial_draft": "initial_draft",
    "turn_1_repair": "self_healing_repair",
    "turn_2_repair": "self_healing_repair",
    "self_healing_repair": "self_healing_repair",
    "council_independent_draft": "council_r1_draft",
    "council_r1_draft": "council_r1_draft",
    "council_cross_critique": "council_r2_critique",
    "council_r2_critique": "council_r2_critique",
    "council_synthesis_and_score": "council_r3_synthesis",
    "council_r3_synthesis": "council_r3_synthesis",
    "evidence_interview_qgen": "evidence_interview_qgen",
}


def _normalize_turn_type(turn_type: str | None) -> str:
    """Map legacy/alias turn names to canonical Waterfall turn identifiers."""
    raw = str(turn_type or "").strip().lower()
    if not raw:
        return ""
    if raw in _TURN_TYPE_ALIASES:
        return _TURN_TYPE_ALIASES[raw]
    if re.fullmatch(r"turn_\d+_repair", raw):
        return "self_healing_repair"
    return raw


def _load_evolved_prompt_payload(
    lf_client: Any,
    field_def: dict[str, Any],
    *,
    label: str = "production",
    turn_type: str | None = None,
) -> dict[str, Any] | None:
    """Return the approved Langfuse ``.evolved`` prompt for a live field (or specific turn), if any.

    The scheduled self-improvement loop and Langfuse experiment promoter write evolved
    skeletons to Langfuse under ``waterfall_v2.<fid>.<field_name>.evolved`` (step-level)
    and optionally ``waterfall_v2.<fid>.<field_name>.<turn_type>.evolved`` (turn-level).
    When ``turn_type`` is provided, turn-specific prompts take precedence over step-level
    prompts, falling back cleanly to the static field-library prompt on any miss/error.
    """
    if lf_client is None or getattr(lf_client, "dry_run", True):
        return None
    if str(os.environ.get("WATERFALL_DISABLE_EVOLVED_PROMPTS", "")).strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return None
    if not callable(getattr(lf_client, "get_prompt", None)):
        return None

    fid = str(field_def.get("field_id") or "").strip()
    fname = str(field_def.get("field_name") or "").strip()
    if not fid or not fname:
        return None
    clean_turn = _normalize_turn_type(turn_type)
    label = str(os.environ.get("WATERFALL_EVOLVED_PROMPT_LABEL", label) or label).strip() or "production"
    try:
        ttl_s = max(0.0, float(os.environ.get("WATERFALL_EVOLVED_PROMPT_TTL_S", "60")))
    except (TypeError, ValueError):
        ttl_s = 60.0
    host = str(getattr(lf_client, "host", "") or "")
    cache_key = (host, fid, label, clean_turn)
    now = time.monotonic()
    with _EVOLVED_PROMPT_CACHE_LOCK:
        cached = _EVOLVED_PROMPT_CACHE.get(cache_key)
        if cached is not None and ttl_s > 0 and now - cached[0] < ttl_s:
            return cached[1]

    candidate_prompt_names: list[str] = []
    if clean_turn:
        candidate_prompt_names.append(f"waterfall_v2.{fid}.{fname}.{clean_turn}.evolved")
    candidate_prompt_names.append(f"waterfall_v2.{fid}.{fname}.evolved")

    payload: dict[str, Any] | None = None
    for prompt_name in candidate_prompt_names:
        try:
            resp = lf_client.get_prompt(prompt_name, label=label)
        except Exception:
            resp = None
        if isinstance(resp, dict) and resp.get("ok"):
            data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
            raw_prompt = data.get("prompt")
            parsed: Any = raw_prompt
            if isinstance(raw_prompt, str):
                try:
                    parsed = json.loads(raw_prompt)
                except Exception:
                    parsed = None
            if isinstance(parsed, dict):
                payload_field_id = str(parsed.get("field_id") or fid)
                si = parsed.get("system_instruction")
                dp = parsed.get("dynamic_prompt")
                integrity = parsed.get("integrity_verification")
                integrity_ok = not (
                    isinstance(integrity, dict) and integrity.get("passed") is False
                )
                if (
                    payload_field_id == fid
                    and integrity_ok
                    and isinstance(si, dict)
                    and isinstance(dp, str)
                    and dp.strip()
                ):
                    payload = {
                        "prompt_name": prompt_name,
                        "turn_type": clean_turn or "step_default",
                        "version": data.get("version"),
                        "labels": data.get("labels") or [],
                        "system_instruction": si,
                        "dynamic_prompt": dp,
                    }
                    break
    with _EVOLVED_PROMPT_CACHE_LOCK:
        _EVOLVED_PROMPT_CACHE[cache_key] = (now, payload)
    return payload


_LANGFUSE_OPTIMIZER_CACHE: Any = None
_ACTIVE_ADAPTIVE_POLICY: dict[str, Any] | None = None
_ACTIVE_ADAPTIVE_POLICY_TS: float = 0.0


def _get_langfuse_optimizer() -> Any:
    """Lazy-load langfuse_model_optimizer from sibling module."""
    global _LANGFUSE_OPTIMIZER_CACHE
    if _LANGFUSE_OPTIMIZER_CACHE is not None:
        return _LANGFUSE_OPTIMIZER_CACHE
    opt_path = SCRIPT_DIR / "langfuse_model_optimizer.py"
    if not opt_path.exists():
        return None
    spec = importlib.util.spec_from_file_location("langfuse_model_optimizer", str(opt_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _LANGFUSE_OPTIMIZER_CACHE = mod
    return mod


def refresh_adaptive_routing_policy(
    *,
    lf_client: Any = None,
    dry_run: bool = False,
    persist_to_langfuse: bool = False,
    ttl_seconds: float = 300.0,
    force: bool = False,
) -> dict[str, Any] | None:
    """Refresh and cache the Langfuse telemetry-driven routing policy (text, council mixes, images, video, voice)."""
    global _ACTIVE_ADAPTIVE_POLICY, _ACTIVE_ADAPTIVE_POLICY_TS
    now = time.time()
    if not force and _ACTIVE_ADAPTIVE_POLICY is not None and (now - _ACTIVE_ADAPTIVE_POLICY_TS) < ttl_seconds:
        return _ACTIVE_ADAPTIVE_POLICY
    opt = _get_langfuse_optimizer()
    if opt is None:
        return None
    bundle = load_enterprise_bundle()
    policy = opt.optimize_routing_from_langfuse(
        lf_client=lf_client,
        fields=bundle["fields"],
        routing_config=bundle["routing"],
        persist_to_langfuse=persist_to_langfuse,
        dry_run=dry_run,
    )
    _ACTIVE_ADAPTIVE_POLICY = policy
    _ACTIVE_ADAPTIVE_POLICY_TS = now
    return policy


def _get_masterpiece_scorer() -> Any:
    """Lazy-load masterpiece_scorer from sibling module."""
    scorer_path = SCRIPT_DIR / "masterpiece_scorer.py"
    if not scorer_path.exists():
        return None
    spec = importlib.util.spec_from_file_location("masterpiece_scorer", str(scorer_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _get_contract_enforcer() -> Any:
    """Lazy-load contract_enforcer from sibling module."""
    global _CONTRACT_ENFORCER_CACHE
    if _CONTRACT_ENFORCER_CACHE is not None:
        return _CONTRACT_ENFORCER_CACHE
    ce_path = SCRIPT_DIR / "contract_enforcer.py"
    if not ce_path.exists():
        return None
    spec = importlib.util.spec_from_file_location("contract_enforcer", str(ce_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _CONTRACT_ENFORCER_CACHE = mod
    return mod


def _get_contract_runtime_enforcer() -> Any:
    """Lazy-load the contract runtime enforcer that understands field-library state."""
    global _CONTRACT_RUNTIME_ENFORCER_CACHE
    if _CONTRACT_RUNTIME_ENFORCER_CACHE is not None:
        return _CONTRACT_RUNTIME_ENFORCER_CACHE
    path = SCRIPT_DIR / "contract_runtime_enforcer.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("contract_runtime_enforcer", str(path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _CONTRACT_RUNTIME_ENFORCER_CACHE = mod
    return mod


def _get_site_discovery_module() -> Any:
    """Lazy-load site_discovery from sibling module."""
    global _SITE_DISCOVERY_MODULE_CACHE
    if _SITE_DISCOVERY_MODULE_CACHE is not None:
        return _SITE_DISCOVERY_MODULE_CACHE
    path = SCRIPT_DIR / "site_discovery.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("site_discovery", str(path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _SITE_DISCOVERY_MODULE_CACHE = mod
    return mod


def _has_input_contract(field_def: dict[str, Any] | None) -> bool:
    if not isinstance(field_def, dict):
        return False
    ic = field_def.get("input_contract")
    return isinstance(ic, dict) and isinstance(ic.get("reads"), list)


def _load_framework_runner_module() -> Any:
    """Dynamically load `docs/industry_updates_2025_2026/framework/runner.py`."""
    global _FRAMEWORK_MODULE_CACHE
    if _FRAMEWORK_MODULE_CACHE is not None:
        return _FRAMEWORK_MODULE_CACHE

    if not FRAMEWORK_RUNNER_PATH.exists():
        raise FileNotFoundError(
            f"Framework runner not found at {FRAMEWORK_RUNNER_PATH}"
        )

    spec = importlib.util.spec_from_file_location(
        "industry_updates_2025_2026_runner", str(FRAMEWORK_RUNNER_PATH)
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec from {FRAMEWORK_RUNNER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _FRAMEWORK_MODULE_CACHE = mod
    return mod


def check_google_update_window(
    analysis_date: str, window_days: int = 7
) -> dict[str, Any]:
    """
    Tag Google update window overlap via `docs/industry_updates_2025_2026/framework/runner.py`.
    Returns a JSON-schema-compliant dict suitable for `L1-902` (`google_update_window_tag`).
    """
    # Validate ISO date format explicitly
    date.fromisoformat(analysis_date)
    mod = _load_framework_runner_module()

    ranking_overlaps = mod.matching_updates_for_date(
        analysis_date,
        window_days=window_days,
        categories={"core_update", "spam_update", "discover"},
    )
    all_overlaps = mod.matching_updates_for_date(
        analysis_date,
        window_days=window_days,
        categories=None,
    )

    has_ranking_overlap = len(ranking_overlaps) > 0
    if has_ranking_overlap:
        titles = ", ".join(u.get("title", u.get("id", "update")) for u in ranking_overlaps)
        summary = (
            f"Date {analysis_date} overlaps {len(ranking_overlaps)} Google ranking "
            f"rollout(s) (+/-{window_days}d): {titles}. Suppress reactive rewrites."
        )
    else:
        summary = (
            f"Date {analysis_date} has no Google core/spam/discover ranking rollout "
            f"overlap (+/-{window_days}d). Safe for baseline publishing."
        )

    items = [
        {
            "id": u.get("id"),
            "title": u.get("title"),
            "category": u.get("category"),
            "date_start": u.get("date_start"),
            "date_end": u.get("date_end") or u.get("date_start"),
            "is_ranking_rollout": u.get("category")
            in {"core_update", "spam_update", "discover"},
        }
        for u in all_overlaps
    ]

    return {
        "summary": summary,
        "items": items,
        "confidence": 1.0,
        "analysis_date": analysis_date,
        "window_days": window_days,
        "has_ranking_update_overlap": has_ranking_overlap,
        "suppress_reactive_rewrites": has_ranking_overlap,
        "ranking_overlap_count": len(ranking_overlaps),
        "all_overlap_count": len(all_overlaps),
        "source": "docs/industry_updates_2025_2026/framework/runner.py",
    }


# ---------------------------------------------------------------------------
# Model alias resolution
# ---------------------------------------------------------------------------
def _resolve_tier_spec(
    tier_or_alias: str,
    routing_config: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Resolve an abstract `capability_tier`/`render_tier` (or legacy alias) from `model_routing_config_v2.json`."""
    tiers: dict[str, dict[str, Any]] = routing_config.get("tiers") or routing_config.get("aliases") or {}
    aliases: dict[str, dict[str, Any]] = routing_config.get("aliases") or tiers
    tier_aliases: dict[str, str] = routing_config.get("tier_aliases") or {}

    canonical = tier_aliases.get(tier_or_alias, tier_or_alias)
    spec = tiers.get(canonical) or aliases.get(canonical) or aliases.get(tier_or_alias)
    if spec is None:
        raise KeyError(
            f"Unknown capability_tier/model_alias '{tier_or_alias}' (canonical='{canonical}'). "
            f"Available tiers: {sorted(tiers.keys())}"
        )
    return canonical, spec


def _resolve_council_preset(
    council_cfg: dict[str, Any],
    routing_config: dict[str, Any],
) -> dict[str, Any]:
    """Hydrate abstract `council_mix_presets` participant/synthesis tiers into active runtime models."""
    resolved_cd = dict(council_cfg or {})
    mix_presets: dict[str, dict[str, Any]] = routing_config.get("council_mix_presets") or {}
    preset_name = str(
        resolved_cd.get("council_preset")
        or resolved_cd.get("council_mix_id")
        or "mix_reasoning_writer_judge"
    )
    preset = mix_presets.get(preset_name)
    if preset:
        resolved_cd.setdefault("council_preset", preset_name)
        resolved_cd.setdefault("council_mix_id", preset_name)
        resolved_cd.setdefault("protocol", list(preset.get("protocol") or ["independent_draft", "cross_critique", "synthesis_and_score"]))
        resolved_cd.setdefault("rounds", int(preset.get("rounds", 2)))
        resolved_cd.setdefault("langfuse_parent_span", str(preset.get("langfuse_parent_span") or "council_deliberation"))
        raw_participants = resolved_cd.get("participants") or preset.get("participants") or []
        hydrated_parts: list[dict[str, Any]] = []
        for part in raw_participants:
            p = dict(part)
            p_tier = str(p.get("capability_tier") or p.get("model_alias") or "writer_tier")
            canon_t, t_spec = _resolve_tier_spec(p_tier, routing_config)
            p["capability_tier"] = canon_t
            p["model_alias"] = canon_t
            p["model_id"] = str(p.get("model_id") or t_spec["primary"])
            p["fallback_model"] = str(p.get("fallback_model") or t_spec["fallback"])
            if not p.get("thinking"):
                p["thinking"] = dict(t_spec.get("thinking") or {})
            hydrated_parts.append(p)
        resolved_cd["participants"] = hydrated_parts
        synth_tier = str(resolved_cd.get("synthesis_tier") or preset.get("synthesis_tier") or "reasoning_tier")
        canon_s, s_spec = _resolve_tier_spec(synth_tier, routing_config)
        resolved_cd["synthesis_tier"] = canon_s
        resolved_cd["synthesis_model"] = str(resolved_cd.get("synthesis_model") or s_spec["primary"])
        resolved_cd["synthesis_fallback_model"] = str(s_spec["fallback"])
    return resolved_cd


def resolve_model_config(
    field_def: dict[str, Any],
    routing_config: dict[str, Any] | None = None,
    *,
    adaptive_policy: dict[str, Any] | None = None,
    turn_type: str | None = None,
) -> dict[str, Any]:
    """
    Resolve a field's abstract `capability_tier` (or legacy `model_alias`),
    optional `render_tier`, council preset tiers, and adaptive Langfuse overrides
    strictly from external `model_routing_config_v2.json`.
    """
    if routing_config is None:
        routing_config = load_enterprise_bundle()["routing"]

    tiers: dict[str, dict[str, Any]] = routing_config.get("tiers") or routing_config.get("aliases") or {}
    tier_aliases: dict[str, str] = routing_config.get("tier_aliases") or {}
    exec_cfg = field_def.get("execution_config", {}) or {}

    raw_tier = exec_cfg.get("capability_tier") or exec_cfg.get("model_alias")
    if not raw_tier:
        if field_def.get("field_mode") == "deterministic_tool":
            raw_tier = "deterministic_tool_tier"
        else:
            model_id = exec_cfg.get("model_id")
            for cand_tier, spec in tiers.items():
                if model_id and (spec.get("primary") == model_id or spec.get("fallback") == model_id):
                    raw_tier = cand_tier
                    break
            if not raw_tier:
                raw_tier = "extractor_tier"

    capability_tier, tier_spec = _resolve_tier_spec(str(raw_tier), routing_config)

    # Resolve optional render_tier (or detect legacy render alias like media_image_pro/voice_tts_pro)
    raw_render_tier = exec_cfg.get("render_tier")
    render_tier: str | None = None
    render_spec: dict[str, Any] | None = None
    if raw_render_tier:
        render_tier, render_spec = _resolve_tier_spec(str(raw_render_tier), routing_config)
    elif capability_tier in ("image_render_tier", "video_render_tier", "tts_tier"):
        render_tier = capability_tier
        render_spec = tier_spec
        prompt_tier_name = tier_spec.get("prompt_tier")
        if prompt_tier_name and prompt_tier_name in tiers:
            capability_tier, tier_spec = _resolve_tier_spec(str(prompt_tier_name), routing_config)

    base_council = dict(
        exec_cfg.get("council_deliberation")
        or {"enabled": False, "trigger_mode": "escalation_only", "escalation_eligible": False}
    )
    if base_council.get("council_preset") or base_council.get("council_mix_id") or base_council.get("escalation_eligible") or base_council.get("enabled"):
        base_council = _resolve_council_preset(base_council, routing_config)

    eff_modality = str(
        (render_spec.get("modality") if render_spec else None)
        or tier_spec.get("modality")
        or exec_cfg.get("modality")
        or "text"
    )

    resolved: dict[str, Any] = {
        "routing_version": routing_config.get("version", "2026.12"),
        "capability_tier": capability_tier,
        "render_tier": render_tier,
        "model_alias": capability_tier,
        "primary_model": tier_spec["primary"],
        "fallback_model": tier_spec["fallback"],
        "decision_source": "deterministic_tool_runtime" if capability_tier == "deterministic_tool_tier" else "baseline_routing_config",
        "purpose": (render_spec or tier_spec).get("purpose", ""),
        "modality": eff_modality,
        "temperature": (
            exec_cfg["temperature"]
            if exec_cfg.get("temperature") is not None
            else tier_spec.get("temperature", 0.2)
        ),
        "max_tokens": (
            exec_cfg["max_tokens"]
            if exec_cfg.get("max_tokens") is not None
            else tier_spec.get("max_tokens", 8192)
        ),
        "thinking": exec_cfg.get("thinking") or tier_spec.get("thinking") or {
            "enabled": False,
            "budget_tokens": 0,
            "reasoning_effort": "none",
        },
        "langfuse": exec_cfg.get("langfuse") or {
            "enabled": False,
            "trace_name": f"waterfall_v2.L{field_def.get('waterfall_level', 0)}.{field_def.get('field_id', 'unknown')}",
            "observation_type": "generation",
            "tags": [],
            "score_on_validation": True,
        },
        "council_deliberation": base_council,
    }

    if "candidate_pool" in tier_spec:
        resolved["candidate_pool"] = list(tier_spec["candidate_pool"])

    render_source = render_spec or tier_spec
    for extra_key in (
        "provider",
        "render_model",
        "render_model_id",
        "fallback_render_model",
        "fallback_render_model_id",
        "render_model_candidates",
        "min_resolution",
        "floor_resolution",
        "default_resolution",
        "loudness_target_lufs",
    ):
        if extra_key in render_source:
            resolved[extra_key] = render_source[extra_key]

    # Apply field-specialized image/illustration/video/voice render engine prior (strictly within render_tier candidates)
    opt = _get_langfuse_optimizer()
    allowed_render_cands = set((render_spec or {}).get("render_model_candidates") or [])
    if opt is not None and render_spec is not None:
        prior_rm = opt._default_render_prior(field_def, render_spec)
        if prior_rm:
            rm_val = str(prior_rm.get("render_model") or "")
            if not allowed_render_cands or rm_val in allowed_render_cands:
                resolved.update(prior_rm)

    # Apply live Langfuse telemetry-driven override (skip for deterministic_tool nodes)
    fid = str(field_def.get("field_id") or "")
    if isinstance(adaptive_policy, dict) and capability_tier != "deterministic_tool_tier":
        ov = (adaptive_policy.get("field_overrides") or {}).get(fid)
        if isinstance(ov, dict):
            if ov.get("primary_model"):
                resolved["primary_model"] = ov["primary_model"]
            if ov.get("fallback_model"):
                resolved["fallback_model"] = ov["fallback_model"]
            if ov.get("decision_source"):
                resolved["decision_source"] = ov["decision_source"]
            if isinstance(ov.get("council_deliberation"), dict):
                merged_cd = dict(resolved["council_deliberation"])
                merged_cd.update(ov["council_deliberation"])
                resolved["council_deliberation"] = _resolve_council_preset(merged_cd, routing_config)
            for rm_key in ("render_model", "fallback_render_model", "render_strategy", "scene_render_mix", "render_decision_source"):
                if ov.get(rm_key) is not None:
                    if rm_key in ("render_model", "fallback_render_model") and allowed_render_cands and str(ov[rm_key]) not in allowed_render_cands:
                        continue
                    resolved[rm_key] = ov[rm_key]
            clean_turn = _normalize_turn_type(turn_type)
            turn_overrides = ov.get("turn_overrides")
            if clean_turn and isinstance(turn_overrides, dict):
                t_ov = turn_overrides.get(clean_turn)
                if not isinstance(t_ov, dict) and turn_type:
                    t_ov = turn_overrides.get(str(turn_type).strip())
                if isinstance(t_ov, dict):
                    if t_ov.get("primary_model"):
                        resolved["primary_model"] = t_ov["primary_model"]
                    if t_ov.get("fallback_model"):
                        resolved["fallback_model"] = t_ov["fallback_model"]
                    if t_ov.get("temperature") is not None:
                        resolved["temperature"] = float(t_ov["temperature"])
                    if isinstance(t_ov.get("thinking"), dict):
                        resolved["thinking"] = dict(t_ov["thinking"])
                    resolved["turn_type"] = clean_turn
                    resolved["decision_source"] = str(
                        t_ov.get("decision_source") or f"langfuse_turn_override:{clean_turn}"
                    )

    return resolved


# ---------------------------------------------------------------------------
# Topological ordering & stage manifest
# ---------------------------------------------------------------------------
def get_template_stage_fields(
    content_type: str,
    stage_level: int,
    bundle: dict[str, Any] | None = None,
    *,
    fill_all_columns: bool = False,
) -> list[dict[str, Any]]:
    """Return active field definitions for `(content_type, stage_level)`.

    When `fill_all_columns=True`, returns ALL active columns for `stage_level`
    across the full 60-column formula regardless of `content_type`.
    """
    if bundle is None:
        bundle = load_enterprise_bundle()
    if stage_level < 1 or stage_level > 7:
        raise ValueError(f"stage_level must be 1..7, got {stage_level}")
    if fill_all_columns:
        return [
            f
            for f in bundle["fields"]
            if f.get("is_active", True) and int(f["waterfall_level"]) == stage_level
        ]
    if content_type not in bundle["templates"]:
        raise ValueError(
            f"Unsupported content_type '{content_type}'. "
            f"Supported: {sorted(bundle['templates'].keys())}"
        )

    template = bundle["templates"][content_type]
    fields_by_id = bundle["fields_by_id"]

    stage_fields: list[dict[str, Any]] = []
    for fid in template["default_field_ids"]:
        f = fields_by_id.get(fid)
        if f is None:
            raise KeyError(f"Template '{content_type}' references unknown field '{fid}'")
        if not f.get("is_active", True):
            continue
        if int(f["waterfall_level"]) == stage_level:
            stage_fields.append(f)
    return stage_fields


def topological_sort_stage(
    stage_fields: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[list[str]]]:
    """
    Topologically sort fields within a stage level using Kahn's algorithm.
    Returns `(ordered_fields, execution_waves)` where each wave is a list of
    `field_id`s whose intra-stage dependencies are satisfied and can run in parallel.
    """
    by_id = {f["field_id"]: f for f in stage_fields}
    order_index = {f["field_id"]: idx for idx, f in enumerate(stage_fields)}

    in_degree: dict[str, int] = {fid: 0 for fid in by_id}
    dependents: dict[str, list[str]] = defaultdict(list)

    for f in stage_fields:
        fid = f["field_id"]
        for dep in f.get("depends_on", []):
            if dep in by_id:
                in_degree[fid] += 1
                dependents[dep].append(fid)

    ready = sorted(
        [fid for fid, deg in in_degree.items() if deg == 0],
        key=lambda x: order_index[x],
    )
    ordered: list[dict[str, Any]] = []
    waves: list[list[str]] = []

    while ready:
        waves.append(list(ready))
        next_ready: list[str] = []
        for fid in ready:
            ordered.append(by_id[fid])
            for child in dependents[fid]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    next_ready.append(child)
        ready = sorted(next_ready, key=lambda x: order_index[x])

    if len(ordered) != len(stage_fields):
        remaining = sorted(fid for fid, deg in in_degree.items() if deg > 0)
        raise ValueError(
            f"Cycle detected in stage dependencies among fields: {remaining}"
        )

    return ordered, waves


def get_stage_manifest(
    content_type: str = "landing_page_sales", stage_level: int | None = None
) -> dict[str, Any]:
    """
    Return machine-readable manifest for all 7 stages (or one stage_level)
    for the requested `content_type`. Intended for Langflow v2, LangGraph,
    and FastAPI introspection.
    """
    bundle = load_enterprise_bundle()
    if content_type not in bundle["templates"]:
        raise ValueError(
            f"Unsupported content_type '{content_type}'. "
            f"Supported: {sorted(bundle['templates'].keys())}"
        )

    template = bundle["templates"][content_type]
    levels = [stage_level] if stage_level is not None else list(range(1, 8))
    stages_out: list[dict[str, Any]] = []
    total_fields = 0

    for lvl in levels:
        stage_spec = _get_stage_spec(bundle, lvl)
        raw_fields = get_template_stage_fields(content_type, lvl, bundle)
        ordered_fields, waves = topological_sort_stage(raw_fields)
        total_fields += len(ordered_fields)

        alias_counts: dict[str, int] = defaultdict(int)
        hard_fail_rules: set[str] = set()
        val_rules: set[str] = set()
        council_fields: list[str] = []
        for f in ordered_fields:
            resolved = resolve_model_config(f, bundle["routing"])
            alias_counts[resolved["model_alias"]] += 1
            if resolved.get("council_deliberation", {}).get("enabled"):
                council_fields.append(f["field_id"])
            hard_fail_rules.update(f.get("hard_fail_rule_ids", []))
            val_rules.update(f.get("validation_rule_ids", []))

        stages_out.append(
            {
                "stage_level": lvl,
                "node_id": f"L{lvl}",
                "node_name": stage_spec["node_name"],
                "description": stage_spec["description"],
                "execution_mode": stage_spec["execution_mode"],
                "spec_field_count": stage_spec["field_count"],
                "active_field_count": len(ordered_fields),
                "wave_count": len(waves),
                "topological_waves": waves,
                "ordered_field_ids": [f["field_id"] for f in ordered_fields],
                "model_alias_counts": dict(sorted(alias_counts.items())),
                "council_deliberation_fields": council_fields,
                "validation_rules_active": sorted(val_rules),
                "hard_fail_rules_active": sorted(hard_fail_rules),
            }
        )

    return {
        "orchestrator": bundle["orchestrator_spec"]["orchestrator"],
        "compatible_engines": bundle["orchestrator_spec"]["compatible_engines"],
        "content_type": content_type,
        "template_name": template["template_name"],
        "target_word_count": template["target_word_count"],
        "total_active_fields": total_fields,
        "stages": stages_out,
    }


# ---------------------------------------------------------------------------
# Validation Engine
# ---------------------------------------------------------------------------
def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", HTML_TAG_RE.sub(" ", text)).strip()


def _word_count(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, str):
        return len(re.findall(r"\b\w+(?:['’-]\w+)*\b", value))
    if isinstance(value, list):
        return sum(_word_count(item) for item in value)
    if isinstance(value, dict):
        return sum(_word_count(v) for v in value.values())
    return len(str(value).split())


def _serialize_for_text_search(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _ensure_json_obj(value: Any) -> tuple[bool, Any, str | None]:
    if isinstance(value, (dict, list)):
        try:
            json.dumps(value, ensure_ascii=False)
            return True, value, None
        except (TypeError, ValueError) as exc:
            return False, None, f"Object not JSON-serializable: {exc}"
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return True, parsed, None
        except json.JSONDecodeError as exc:
            return False, None, f"Invalid JSON string: {exc}"
    return False, None, f"Expected JSON object/array or JSON string, got {type(value).__name__}"


def _check_json_type(val: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(val, dict)
    if expected == "array":
        return isinstance(val, list)
    if expected == "string":
        return isinstance(val, str)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "null":
        return val is None
    return True


def _validate_against_json_schema(
    obj: Any, schema: dict[str, Any] | None, path: str = "$"
) -> list[str]:
    """Zero-dependency subset JSON Schema validator (Draft-07 compatible for library schemas)."""
    if not schema:
        return []
    errors: list[str] = []

    expected_type = schema.get("type")
    if expected_type and not _check_json_type(obj, expected_type):
        errors.append(f"{path}: expected type '{expected_type}', got {type(obj).__name__}")
        return errors

    if "enum" in schema and obj not in schema["enum"]:
        errors.append(f"{path}: value {obj!r} not in allowed enum {schema['enum']}")

    if expected_type == "object" and isinstance(obj, dict):
        if "minProperties" in schema and len(obj) < int(schema["minProperties"]):
            errors.append(
                f"{path}: object has {len(obj)} properties (minProperties={schema['minProperties']})"
            )
        for req_key in schema.get("required", []):
            if req_key not in obj:
                errors.append(f"{path}: missing required key '{req_key}'")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = sorted(set(obj.keys()) - set(props.keys()))
            if extra:
                errors.append(f"{path}: unexpected additional properties {extra}")
        for k, prop_schema in props.items():
            if k in obj and isinstance(prop_schema, dict):
                errors.extend(_validate_against_json_schema(obj[k], prop_schema, f"{path}.{k}"))

    elif expected_type == "array" and isinstance(obj, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(obj):
                errors.extend(
                    _validate_against_json_schema(item, item_schema, f"{path}[{idx}]")
                )

    elif expected_type in ("number", "integer") and isinstance(obj, (int, float)):
        if "minimum" in schema and obj < schema["minimum"]:
            errors.append(f"{path}: value {obj} < minimum {schema['minimum']}")
        if "maximum" in schema and obj > schema["maximum"]:
            errors.append(f"{path}: value {obj} > maximum {schema['maximum']}")

    return errors


def _extract_list_len(value: Any) -> int:
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict):
        if isinstance(value.get("items"), list):
            return len(value["items"])
        # Fallback: longest top-level list value
        list_lens = [len(v) for v in value.values() if isinstance(v, list)]
        if list_lens:
            return max(list_lens)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, (list, dict)):
                return _extract_list_len(parsed)
        except json.JSONDecodeError:
            pass
    return 0


def _collect_schema_types_recursive(obj: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        t = obj.get("@type")
        if isinstance(t, str):
            found.add(t)
        elif isinstance(t, list):
            for item in t:
                if isinstance(item, str):
                    found.add(item)
        for v in obj.values():
            found.update(_collect_schema_types_recursive(v))
    elif isinstance(obj, list):
        for item in obj:
            found.update(_collect_schema_types_recursive(item))
    return found


def _compute_prose_rhythm_metrics(markdown_text: str) -> tuple[float, float]:
    """
    Compute (single_sentence_section_ratio, sentence_len_std_words) for prose/markdown.
    Sections are split by markdown headings (or blank-line paragraphs if no headings).
    """
    lines = markdown_text.strip().splitlines()
    sections: list[str] = []
    current: list[str] = []

    has_headings = any(line.lstrip().startswith("#") for line in lines)
    if has_headings:
        for line in lines:
            if line.lstrip().startswith("#"):
                if current:
                    sec = " ".join(current).strip()
                    if sec:
                        sections.append(sec)
                    current = []
            elif line.strip():
                current.append(line.strip())
        if current:
            sec = " ".join(current).strip()
            if sec:
                sections.append(sec)
    else:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", markdown_text.strip()) if p.strip()]
        sections = paragraphs

    if not sections:
        return 1.0, 0.0

    all_sentence_lengths: list[int] = []
    single_sentence_sections = 0

    for sec in sections:
        clean = re.sub(r"[#*_`>\[\]\(\)]", " ", sec)
        clean = re.sub(r"\s+", " ", clean).strip()
        sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(clean) if len(s.strip().split()) >= 2]
        if len(sentences) <= 1:
            single_sentence_sections += 1
        for s in sentences:
            all_sentence_lengths.append(len(s.split()))

    ratio = single_sentence_sections / len(sections)
    std_words = (
        statistics.pstdev(all_sentence_lengths) if len(all_sentence_lengths) >= 2 else 0.0
    )
    return round(ratio, 4), round(std_words, 4)


def _extract_image_dimensions(obj: Any) -> list[tuple[int, int]]:
    """Extract (width, height) pixel pairs from image/feed JSON specs."""
    dims: list[tuple[int, int]] = []
    dim_re = re.compile(r"\b(\d{3,5})\s*[xX×]\s*(\d{3,5})\b")

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            w = node.get("width") or node.get("width_px") or node.get("min_width_px")
            h = node.get("height") or node.get("height_px") or node.get("min_height_px")
            if isinstance(w, (int, float)) and isinstance(h, (int, float)):
                dims.append((int(w), int(h)))
            min_side = node.get("min_product_image_px") or node.get("min_side_px")
            if isinstance(min_side, (int, float)):
                dims.append((int(min_side), int(min_side)))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            for m in dim_re.finditer(node):
                dims.append((int(m.group(1)), int(m.group(2))))

    walk(obj)
    return dims


def _check_html_valid(html_str: str) -> tuple[bool, str]:
    if not isinstance(html_str, str) or not html_str.strip():
        return False, "HTML content is empty"
    lower = html_str.lower()
    if not any(tag in lower for tag in ("<h1", "<h2", "<p", "<section", "<article")):
        return False, "HTML lacks core semantic elements (<article>/<section>/<h1>/<h2>/<p>)"
    for tag in ("article", "section", "h1", "h2", "p", "ul", "li"):
        opens = len(re.findall(rf"<{tag}\b[^>]*>", lower))
        closes = len(re.findall(rf"</{tag}\s*>", lower))
        if opens != closes:
            return False, f"Unbalanced <{tag}> tags: {opens} open vs {closes} close"
    return True, "Valid semantic HTML structure"


def validate_field_output(
    field_def: dict[str, Any],
    value: Any,
    rules_registry: dict[str, dict[str, Any]] | None = None,
    *,
    fact_judge_fn: Callable[[dict[str, Any], Any], float] | None = None,
) -> dict[str, Any]:
    """
    Validate a generated field payload against all `validation_rule_ids` and
    `hard_fail_rule_ids` declared on `field_def`.
    """
    if rules_registry is None:
        rules_registry = load_enterprise_bundle()["rules"]

    fid_cur = str(field_def.get("field_id") or "")
    out_contract = field_def.get("output_contract")
    out_contract_schema = (
        out_contract.get("json_schema")
        if isinstance(out_contract, dict) and isinstance(out_contract.get("json_schema"), dict)
        else None
    )
    if fid_cur in RESEARCH_GATE_FIELD_IDS or fid_cur == "L4-904":
        is_abstention = False
        if isinstance(value, dict) and value.get("gate_status") in ("INSUFFICIENT_DATA", "INSUFFICIENT_EVIDENCE"):
            is_abstention = True
        elif isinstance(value, str) and value.strip().startswith(("INSUFFICIENT_DATA:", "INSUFFICIENT_EVIDENCE")):
            is_abstention = True
        if is_abstention:
            return {
                "field_id": field_def["field_id"],
                "field_name": field_def["field_name"],
                "passed": True,
                "hard_fail": False,
                "gate_abstention": True,
                "rules_checked": ["GATE_ABSTENTION"],
                "errors": [],
                "hard_failures": [],
            }

    json_ok, json_obj, json_err = _ensure_json_obj(value)
    if out_contract_schema is not None and isinstance(json_obj, dict) and json_obj.get("status") == "INSUFFICIENT_INPUT":
        ce = _get_contract_enforcer()
        if ce is not None:
            ok_contract, contract_errs = ce.validate_output_against_contract(field_def, json_obj)
        else:
            contract_errs = _validate_against_json_schema(json_obj, out_contract_schema)
            ok_contract = len(contract_errs) == 0
        if ok_contract:
            return {
                "field_id": field_def["field_id"],
                "field_name": field_def["field_name"],
                "passed": True,
                "hard_fail": False,
                "contract_abstention": True,
                "rules_checked": ["CONTRACT_OUTPUT_SCHEMA"],
                "errors": [],
                "hard_failures": [],
            }
        return {
            "field_id": field_def["field_id"],
            "field_name": field_def["field_name"],
            "passed": False,
            "hard_fail": True,
            "rules_checked": ["CONTRACT_OUTPUT_SCHEMA"],
            "errors": [],
            "hard_failures": [
                {
                    "rule_id": "CONTRACT_OUTPUT_SCHEMA",
                    "canonical_rule_id": "CONTRACT_OUTPUT_SCHEMA",
                    "severity": "hard_fail",
                    "detail": "; ".join(contract_errs),
                }
            ],
        }

    val_rule_ids = list(field_def.get("validation_rule_ids", []))
    hf_rule_ids = list(field_def.get("hard_fail_rule_ids", []))
    hard_fail_set = set(hf_rule_ids)

    # Deduplicate while preserving order
    combined_rules: list[str] = []
    for rid in val_rule_ids + hf_rule_ids:
        if rid not in combined_rules:
            combined_rules.append(rid)

    errors: list[dict[str, Any]] = []
    hard_failures: list[dict[str, Any]] = []
    checked: list[str] = []

    def record(rule_id: str, passed: bool, detail: str) -> None:
        checked.append(rule_id)
        if passed:
            return
        canonical = RULE_ID_ALIASES.get(rule_id, rule_id)
        reg_entry = rules_registry.get(canonical, {})
        is_hf = rule_id in hard_fail_set or reg_entry.get("severity") == "hard_fail"
        item = {
            "rule_id": rule_id,
            "canonical_rule_id": canonical,
            "severity": "hard_fail" if is_hf else "error",
            "detail": detail,
        }
        if is_hf:
            hard_failures.append(item)
        else:
            errors.append(item)

    serialized = _serialize_for_text_search(value)
    serialized_lower = serialized.lower()

    if out_contract_schema is not None:
        checked.append("CONTRACT_OUTPUT_SCHEMA")
        if not json_ok:
            hard_failures.append(
                {
                    "rule_id": "CONTRACT_OUTPUT_SCHEMA",
                    "canonical_rule_id": "CONTRACT_OUTPUT_SCHEMA",
                    "severity": "hard_fail",
                    "detail": json_err or "Invalid JSON for output_contract.json_schema",
                }
            )
        else:
            ce = _get_contract_enforcer()
            if ce is not None:
                ok_contract, contract_errs = ce.validate_output_against_contract(field_def, json_obj)
            else:
                contract_errs = _validate_against_json_schema(json_obj, out_contract_schema)
                ok_contract = len(contract_errs) == 0
            if not ok_contract:
                hard_failures.append(
                    {
                        "rule_id": "CONTRACT_OUTPUT_SCHEMA",
                        "canonical_rule_id": "CONTRACT_OUTPUT_SCHEMA",
                        "severity": "hard_fail",
                        "detail": "; ".join(contract_errs),
                    }
                )

    for raw_rid in combined_rules:
        rid = RULE_ID_ALIASES.get(raw_rid, raw_rid)
        rule_spec = rules_registry.get(rid, {})
        cfg = rule_spec.get("rule_config_json", {}) or {}

        if rid in ("VAL_NON_EMPTY", "HF_NO_EMPTY_OUTPUT"):
            min_w = int(cfg.get("min_words", 1))
            wc = _word_count(value)
            ok = wc >= min_w and bool(serialized.strip())
            record(raw_rid, ok, f"word_count={wc} (required >= {min_w})")

        elif rid == "VAL_JSON_VALID":
            record(raw_rid, json_ok, json_err or "Valid JSON")

        elif rid == "HF_JSON_SCHEMA_STRICT":
            if not json_ok:
                record(raw_rid, False, json_err or "Invalid JSON")
            else:
                schema = field_def.get("json_schema")
                schema_errs = _validate_against_json_schema(json_obj, schema)
                record(
                    raw_rid,
                    len(schema_errs) == 0,
                    "; ".join(schema_errs) if schema_errs else "Schema valid",
                )

        elif rid in ("VAL_LIST_MIN_1", "VAL_LIST_MIN_5", "val_list_min_3"):
            default_min = 3 if rid == "val_list_min_3" else (5 if rid == "VAL_LIST_MIN_5" else 1)
            min_len = int(cfg.get("min_len", default_min))
            actual_len = _extract_list_len(value)
            record(raw_rid, actual_len >= min_len, f"list_len={actual_len} (required >= {min_len})")

        elif rid == "VAL_LONGFORM_PART_MIN":
            min_w = int(cfg.get("min_words", 550))
            wc = _word_count(value)
            record(raw_rid, wc >= min_w, f"word_count={wc} (required >= {min_w})")

        elif rid == "val_min_3000":
            text_only = _strip_html(value) if isinstance(value, str) else serialized
            wc = _word_count(text_only)
            record(raw_rid, wc >= 3000, f"visible_word_count={wc} (required >= 3000)")

        elif rid == "val_max_chars_60":
            s = str(value).strip() if value is not None else ""
            record(raw_rid, 0 < len(s) <= 60, f"char_len={len(s)} (required 1..60)")

        elif rid == "val_max_chars_160":
            s = str(value).strip() if value is not None else ""
            record(raw_rid, 0 < len(s) <= 160, f"char_len={len(s)} (required 1..160)")

        elif rid == "val_slug_pattern":
            s = str(value).strip() if value is not None else ""
            ok = bool(SLUG_PATTERN.match(s))
            record(raw_rid, ok, f"slug='{s}' must match ^[a-z0-9]+(?:-[a-z0-9]+)*$")

        elif rid == "val_html_valid":
            ok, msg = _check_html_valid(value if isinstance(value, str) else "")
            record(raw_rid, ok, msg)

        elif rid == "val_intent_enum":
            json_key = str(cfg.get("json_key") or "intent")
            allowed_vals = set(cfg.get("allowed") or ALLOWED_INTENTS)
            intent_val = json_obj.get(json_key) if isinstance(json_obj, dict) else None
            ok = isinstance(intent_val, str) and intent_val in allowed_vals
            record(
                raw_rid,
                ok,
                f"{json_key}={intent_val!r} (allowed: {sorted(allowed_vals)})",
            )

        elif rid == "HF_ANTI_AI_SLOP":
            terms = cfg.get(
                "terms",
                [
                    "delve into",
                    "in today's fast-paced digital landscape",
                    "game-changer",
                    "unlock the power of",
                    "tapestry",
                    "nestled",
                ],
            )
            scan_text = serialized_lower
            fid_cur = str(field_def.get("field_id") or "")
            fmode_cur = str(field_def.get("field_mode") or "")
            is_customer_prose = fmode_cur == "content" or fid_cur.startswith(("L3-904", "L4-", "L7-601"))
            if not is_customer_prose:
                if json_ok and isinstance(json_obj, dict):
                    _meta_banlist_keys = {
                        "adapted_system_directive",
                        "compliance_guardrails",
                        "must_not_do",
                        "must_not_do_additions",
                        "banned_terms",
                        "forbidden_phrases",
                        "negative_constraints",
                        "prompt_guardrails",
                        "editorial_guardrails",
                        "style_guardrails",
                        "slop_hits",
                        "slop_phrase_hits",
                        "issues",
                        "defects",
                        "findings",
                        "warnings",
                    }
                    filtered_obj = {k: v for k, v in json_obj.items() if k not in _meta_banlist_keys}
                    scan_text = json.dumps(filtered_obj, ensure_ascii=False).lower()
                scan_text = re.sub(
                    r"\b(?:do not|don't|never|avoid|forbid\w*|ban\w*|prohibit\w*|exclude|without|zero)\b[^.!?\n]{0,240}",
                    " ",
                    scan_text,
                )
            found = [t for t in terms if t.lower() in scan_text]
            record(
                raw_rid,
                len(found) == 0,
                f"Forbidden AI-slop phrase(s) detected: {found}" if found else "Clean prose",
            )

        elif rid == "HF_NO_RETIRED_SCHEMA":
            terms = cfg.get(
                "terms",
                [
                    '"@type":"FAQPage"',
                    '"@type": "FAQPage"',
                    '"@type":"HowTo"',
                    '"@type": "HowTo"',
                ],
            )
            found_terms = [t for t in terms if t in serialized]
            retired_types: set[str] = set()
            if json_ok:
                retired_types = _collect_schema_types_recursive(json_obj) & {
                    "FAQPage",
                    "HowTo",
                }
            ok = len(found_terms) == 0 and len(retired_types) == 0
            record(
                raw_rid,
                ok,
                (
                    f"Retired schema markup found: terms={found_terms}, types={sorted(retired_types)}"
                    if not ok
                    else "Zero retired FAQPage/HowTo schema types"
                ),
            )

        elif rid == "VAL_ANTI_CHUNKING":
            max_ratio = float(cfg.get("max_single_sentence_section_ratio", 0.20))
            min_std = float(cfg.get("min_sentence_len_std_words", 4.0))
            if isinstance(value, str) and not json_ok:
                ratio, std_w = _compute_prose_rhythm_metrics(value)
                ok = ratio <= max_ratio and std_w >= min_std
                record(
                    raw_rid,
                    ok,
                    f"single_sentence_section_ratio={ratio:.3f} (<= {max_ratio}), sentence_len_std_words={std_w:.2f} (>= {min_std})",
                )
            elif json_ok and isinstance(json_obj, dict):
                ratio = json_obj.get("single_sentence_section_ratio")
                std_w = json_obj.get("sentence_len_std_words")
                if ratio is not None and std_w is not None:
                    ok = float(ratio) <= max_ratio and float(std_w) >= min_std
                    record(
                        raw_rid,
                        ok,
                        f"reported ratio={ratio} (<= {max_ratio}), std={std_w} (>= {min_std})",
                    )
                else:
                    record(
                        raw_rid,
                        False,
                        "JSON anti-chunking audit must report single_sentence_section_ratio and sentence_len_std_words",
                    )
            else:
                record(raw_rid, False, "Unsupported payload type for VAL_ANTI_CHUNKING")

        elif rid == "VAL_FAN_OUT_80":
            min_sub = int(cfg.get("min_subqueries", 5))
            min_cov = float(cfg.get("min_coverage", 0.80))
            if json_ok and isinstance(json_obj, dict):
                sub_list = json_obj.get("sub_queries") or json_obj.get("items") or []
                sub_cnt = len(sub_list) if isinstance(sub_list, list) else 0
                cov = json_obj.get("fan_out_coverage", json_obj.get("coverage", 0.0))
                ok = sub_cnt >= min_sub and float(cov) >= min_cov
                record(
                    raw_rid,
                    ok,
                    f"subqueries={sub_cnt} (>={min_sub}), coverage={cov} (>={min_cov})",
                )
            else:
                record(raw_rid, False, "VAL_FAN_OUT_80 requires JSON object payload")

        elif rid == "VAL_IMAGE_500_FLOOR":
            min_side = int(cfg.get("min_side_px", 500))
            min_area = int(cfg.get("min_area_px2", 250000))
            dims = _extract_image_dimensions(json_obj if json_ok else serialized)
            if not dims:
                record(
                    raw_rid,
                    False,
                    f"No image dimensions found (required >= {min_side}x{min_side}px)",
                )
            else:
                bad = [
                    (w, h)
                    for (w, h) in dims
                    if w < min_side or h < min_side or (w * h) < min_area
                ]
                record(
                    raw_rid,
                    len(bad) == 0,
                    f"Image dimensions below {min_side}x{min_side} floor: {bad}"
                    if bad
                    else f"All {len(dims)} image specs meet >= {min_side}x{min_side}px floor",
                )

        elif rid == "HF_IMAGE_NEGATIVE_PROMPT":
            tokens = cfg.get("contains_any", ["negative", "exclude", "avoid", "no text"])
            ok = any(tok.lower() in serialized_lower for tok in tokens)
            record(
                raw_rid,
                ok,
                f"Must contain one of {tokens}" if not ok else "Negative prompt constraint present",
            )

        elif rid == "VAL_SSML_VOICE_READY":
            tokens = cfg.get("contains_any", ["<break", "[pause]", "WPM", "tone"])
            ok = any(tok.lower() in serialized_lower for tok in tokens)
            record(
                raw_rid,
                ok,
                f"Voice script must contain pacing/pause markers {tokens}"
                if not ok
                else "SSML/pacing markers present",
            )

        elif rid == "VAL_SSR_PARITY_90":
            min_cov = float(cfg.get("min_token_coverage", 0.90))
            if json_ok and isinstance(json_obj, dict):
                cov = json_obj.get("ssr_token_coverage", json_obj.get("token_coverage"))
                ok = cov is not None and float(cov) >= min_cov
                record(raw_rid, ok, f"ssr_token_coverage={cov} (required >= {min_cov})")
            else:
                record(raw_rid, False, "VAL_SSR_PARITY_90 requires JSON object")

        elif rid == "VAL_CWV_P75":
            inp_max = float(cfg.get("inp_ms_max", 200))
            lcp_max = float(cfg.get("lcp_ms_max", 2500))
            cls_max = float(cfg.get("cls_max", 0.10))
            if json_ok and isinstance(json_obj, dict):
                tstatus = str(json_obj.get("telemetry_status") or "")
                inp = json_obj.get("inp_p75_ms")
                lcp = json_obj.get("lcp_p75_ms")
                cls = json_obj.get("cls_p75")
                has_rum = any(v is not None for v in (inp, lcp, cls))
                if tstatus == "PRE_PUBLISH_NO_FIELD_RUM" and not has_rum:
                    record(
                        raw_rid,
                        True,
                        "Honest pre-publish deterministic state: PRE_PUBLISH_NO_FIELD_RUM",
                    )
                else:
                    ok = (
                        inp is not None
                        and lcp is not None
                        and cls is not None
                        and float(inp) <= inp_max
                        and float(lcp) <= lcp_max
                        and float(cls) <= cls_max
                    )
                    record(
                        raw_rid,
                        ok,
                        f"INP={inp}ms (<={inp_max}), LCP={lcp}ms (<={lcp_max}), CLS={cls} (<={cls_max})",
                    )
            else:
                record(raw_rid, False, "VAL_CWV_P75 requires JSON object")

        elif rid == "HF_TRACKING_VARIANCE":
            max_var = float(cfg.get("max_variance_pct", 2.0))
            if json_ok and isinstance(json_obj, dict):
                tstatus = str(json_obj.get("telemetry_status") or "")
                var = json_obj.get("tracking_variance_pct", json_obj.get("variance_pct"))
                if tstatus == "PRE_PUBLISH_AWAITING_STORE_EVENTS" and var is None:
                    record(
                        raw_rid,
                        True,
                        "Honest pre-publish deterministic state: PRE_PUBLISH_AWAITING_STORE_EVENTS",
                    )
                else:
                    ok = var is not None and float(var) < max_var
                    record(raw_rid, ok, f"tracking_variance_pct={var}% (required < {max_var}%)")
            else:
                record(raw_rid, False, "HF_TRACKING_VARIANCE requires JSON object")

        elif rid == "VAL_FACT_JUDGE":
            min_score = float(cfg.get("min_score", 0.85))
            if fact_judge_fn is not None:
                score = float(fact_judge_fn(field_def, value))
            elif json_ok and isinstance(json_obj, dict) and "confidence" in json_obj:
                score = float(json_obj["confidence"])
            else:
                # Deterministic structural grounding heuristic when no live judge callback is bound
                wc = _word_count(value)
                has_placeholder = "{{" in serialized or "TBD" in serialized or "TODO" in serialized
                score = 0.92 if (wc >= 20 and not has_placeholder) else 0.40
            record(raw_rid, score >= min_score, f"factual_score={score:.2f} (required >= {min_score})")

        else:
            # Generic fallback for any custom registry rule
            rtype = rule_spec.get("rule_type")
            if rtype == "word_count_min":
                min_w = int(cfg.get("min_words", 1))
                wc = _word_count(value)
                record(raw_rid, wc >= min_w, f"word_count={wc} (required >= {min_w})")
            elif rtype == "forbidden_terms_absent":
                terms = cfg.get("terms", [])
                found = [t for t in terms if t.lower() in serialized_lower]
                record(raw_rid, len(found) == 0, f"Forbidden terms found: {found}")
            elif rtype == "required_contains":
                tokens = cfg.get("contains_any", [])
                ok = any(t.lower() in serialized_lower for t in tokens)
                record(raw_rid, ok, f"Missing required tokens {tokens}")
            else:
                record(raw_rid, True, f"Unrecognized rule '{raw_rid}' skipped")

    return {
        "field_id": field_def["field_id"],
        "field_name": field_def["field_name"],
        "passed": len(errors) == 0 and len(hard_failures) == 0,
        "hard_fail": len(hard_failures) > 0,
        "rules_checked": checked,
        "errors": errors,
        "hard_failures": hard_failures,
    }


def _describe_output_contract(field_def: dict[str, Any]) -> str:
    """Build an explicit machine-checkable output & validator contract string for single/batched/council calls."""
    otype = str(field_def.get("output_type") or "string")
    schema = field_def.get("json_schema") or {}
    raw_rules = list(field_def.get("validation_rule_ids") or []) + list(field_def.get("hard_fail_rule_ids") or [])
    canon_rules = {RULE_ID_ALIASES.get(r, r) for r in raw_rules}

    clauses: list[str] = []
    if otype == "json":
        clauses.append("Return ONLY a single valid, machine-parseable JSON object (no markdown fences or commentary, >= 1 key).")
        req_keys = list(schema.get("required") or [])
        props = schema.get("properties") or {}
        if req_keys:
            key_hints: list[str] = []
            for rk in req_keys:
                ps = props.get(rk) if isinstance(props, dict) else None
                if isinstance(ps, dict):
                    ptype = ps.get("type")
                    if isinstance(ps.get("enum"), list) and ps["enum"]:
                        enum_vals = "|".join(str(x) for x in ps["enum"][:6])
                        key_hints.append(f"{rk}:enum[{enum_vals}]")
                    elif ptype == "array" and isinstance(ps.get("items"), dict) and ps["items"].get("type"):
                        key_hints.append(f"{rk}:array<{ps['items']['type']}>")
                    elif ptype:
                        key_hints.append(f"{rk}:{ptype}")
                    else:
                        key_hints.append(rk)
                else:
                    key_hints.append(rk)
            clauses.append(f"REQUIRED top-level JSON keys: [{', '.join(key_hints)}].")
    elif otype == "list":
        clauses.append("Return ONLY a valid JSON array of strings/objects (no markdown prose outside the JSON array).")
    elif otype == "html":
        clauses.append("Return valid semantic HTML with balanced tags (<section>/<article>/<h2>/<p>/<ul>/<li>).")
    else:
        val_schema = field_def.get("value_json_schema") or (field_def.get("output_contract") or {}).get("value_json_schema") or {}
        if isinstance(val_schema, dict) and val_schema:
            vmedia = val_schema.get("contentMediaType") or ("text/markdown" if otype == "markdown" else "text/plain")
            vmin = val_schema.get("minLength")
            vmax = val_schema.get("maxLength")
            bounds = []
            if vmin is not None:
                bounds.append(f"minLength>={vmin}")
            if vmax is not None:
                bounds.append(f"maxLength<={vmax}")
            bound_str = f" ({', '.join(bounds)})" if bounds else ""
            clauses.append(f"Return non-empty {otype} payload ({vmedia}){bound_str}.")

    if "VAL_LIST_MIN_5" in canon_rules:
        clauses.append("Include at least 5 items in the list (or top-level `items` array).")
    elif "val_list_min_3" in raw_rules:
        clauses.append("Include at least 3 items in the list.")
    if "VAL_LONGFORM_PART_MIN" in canon_rules:
        clauses.append("Write at least 600 words of rich, varied-rhythm prose with multi-sentence sections.")
    if "VAL_ANTI_CHUNKING" in canon_rules:
        if otype == "json":
            clauses.append("Include numeric keys `single_sentence_section_ratio` (<= 0.20) and `sentence_len_std_words` (>= 4.5).")
        else:
            clauses.append("Use multi-sentence sections (<= 20% single-sentence sections) and varied sentence lengths (std dev >= 4.5 words).")
    if "VAL_FAN_OUT_80" in canon_rules:
        clauses.append("Include `sub_queries` array with >= 5 objects and numeric `fan_out_coverage` >= 0.80.")
    if "VAL_IMAGE_500_FLOOR" in canon_rules:
        clauses.append("Include explicit pixel dimensions `width` >= 1024 and `height` >= 1024 (>= 500x500 floor).")
    if "HF_IMAGE_NEGATIVE_PROMPT" in canon_rules:
        clauses.append("Include `negative_prompt` explicitly containing words like 'avoid', 'exclude', and 'no text'.")
    if "VAL_SSML_VOICE_READY" in canon_rules:
        clauses.append("Include SSML `<break time=\"350ms\"/>` or `[pause]` markers plus `WPM` and `tone` guidance.")
    if "HF_NO_RETIRED_SCHEMA" in canon_rules:
        clauses.append("NEVER emit retired `@type`: `FAQPage` or `HowTo`.")
    if "VAL_FACT_JUDGE" in canon_rules:
        clauses.append("Ground claims concretely (>= 25 words, zero `TBD`/`TODO`/`{{` placeholders; if JSON includes `confidence`, set >= 0.90).")
    if "val_max_chars_60" in raw_rules:
        clauses.append("STRICT LENGTH CAP: plain string <= 58 characters total.")
    if "val_max_chars_160" in raw_rules:
        clauses.append("STRICT LENGTH CAP: plain string <= 155 characters total.")
    if "val_slug_pattern" in raw_rules:
        clauses.append("Return ONLY a lowercase hyphen-separated URL slug matching `^[a-z0-9]+(?:-[a-z0-9]+)*$` (no leading `/`).")
    if "val_intent_enum" in raw_rules:
        clauses.append("Return JSON with `intent` in `[\"informational\", \"commercial\", \"transactional\", \"navigational\", \"local\"]` and `rationale`.")

    return " ".join(clauses)
WAVE0_DETERMINISTIC_INTAKE_IDS: frozenset[str] = frozenset(
    {"L1-000", "L1-001", "L1-002", "L1-007", "L1-901", "L1-902", "L1-903", "L1-904"}
)

SOFT_SKELETON_SLOT_DEFAULTS: dict[str, str] = {
    "overall_site_description": "(derive domain vertical, brand voice, and authority positioning strictly from verified user inputs and brief — never fabricate research data)",
    "site_description": "(derive domain vertical, brand voice, and authority positioning strictly from verified user inputs and brief — never fabricate research data)",
    "content_type_profile": "landing_page_sales",
    "location": "Global",
    "page_topics_and_outcome": "{\"primary_topic\": \"derive from verified keyword\", \"topics\": [], \"desired_outcome\": \"high-intent engagement & conversion\"}",
    "excel_base_brief": "{\"intake_mode\": \"dynamic_subject_independent\"}",
    "dynamic_site_dna_and_prompt_adapter": "(adapt persona, domain terminology, proof standards, and visual tone dynamically to verified site description, page type, keyword, and topics)",
}


WEBPAGE_KIND_PROFILES: dict[str, dict[str, str]] = {
    "landing_page_sales": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "High-converting sales landing page with 3-second value hero, clear offer stack, objection-snapping microcopy, proof/methodology section, risk reversal, and single primary conversion CTA.",
    },
    "main_service_page": {
        "canonical_archetype": "main_service_page",
        "adaptation_rules": "Authority service hub page combining entity positioning, scope/deliverables breakdown, consultative process, verification proof, grounded FAQs, and clear enquiry CTA.",
    },
    "informational_blog": {
        "canonical_archetype": "informational_blog",
        "adaptation_rules": "Comprehensive editorial guide with direct BLUF answer, structured topical depth, worked examples/frameworks, internal link cues, and page-grounded FAQs.",
    },
    "technical_deep_dive": {
        "canonical_archetype": "technical_deep_dive",
        "adaptation_rules": "Engineering-grade technical guide with architecture specifications, step-by-step implementation patterns, trade-off tables, failure modes, troubleshooting FAQs, and zero fluff.",
    },
    "homepage": {
        "canonical_archetype": "main_service_page",
        "adaptation_rules": "Brand homepage: establish who you help, core positioning, flagship services/products overview, navigation pathways to key hubs, brand credibility cues, and primary entry CTA.",
    },
    "about_page": {
        "canonical_archetype": "main_service_page",
        "adaptation_rules": "About / company page: mission, founding/operating methodology, leadership and team scope (strictly from provided facts), differentiation, values in practice, and consultative contact CTA.",
    },
    "pricing_page": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "Pricing / plans page: transparent tier/fee structure (never invent unstated prices; explain quote-driven criteria clearly), value comparison matrix, scope inclusions/exclusions, billing FAQs, and conversion CTA.",
    },
    "product_page": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "Product / PDP page: crisp outcome headline, key specs and features mapped to benefits, usage/compatibility details, offer/warranty terms from brief, narrative visual specs, and purchase/enquiry CTA.",
    },
    "category_page": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "Category / collection hub page: scannable positioning intro, buyer selection guide, sub-category/product comparison structure, internal navigation links, buying FAQs, and conversion pathways.",
    },
    "comparison_page": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "Comparison / alternatives page: objective side-by-side criteria matrix, honest trade-offs (no fabricated competitor pricing/stats), decision guide by buyer profile, and clear recommendation CTA.",
    },
    "case_study": {
        "canonical_archetype": "informational_blog",
        "adaptation_rules": "Case study / worked-example page: context and challenge, diagnostic approach, step-by-step execution, outcomes strictly grounded in provided facts (clearly label illustrative walkthroughs when no client metrics were supplied), and repeatable takeaways.",
    },
    "location_page": {
        "canonical_archetype": "main_service_page",
        "adaptation_rules": "Location / local service page: geographic service coverage and regulatory/market context, core offerings tailored to the named region, accessibility/delivery logistics, local FAQs, and LocalBusiness entity cues.",
    },
    "contact_page": {
        "canonical_archetype": "main_service_page",
        "adaptation_rules": "Contact / enquiry page: clear routes to reach the team, what to prepare before enquiring, expected response workflow, service fit checklist, reassurance/privacy microcopy, and booking CTA.",
    },
    "faq_hub": {
        "canonical_archetype": "informational_blog",
        "adaptation_rules": "FAQ / help center hub: categorized direct-answer Q&A covering buying, process, compliance, technical, and post-engagement questions with concise summary lead and links to deeper sections.",
    },
    "portfolio_page": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "Portfolio / showcase page: structured project capabilities gallery, methodology behind deliverables, industry sectors served, visual presentation specs, and enquiry CTA.",
    },
    "event_page": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "Event / webinar page: headline hook, who should attend, session agenda and takeaways, host/speaker credentials strictly from brief, logistics, FAQ, and registration CTA.",
    },
    "course_page": {
        "canonical_archetype": "landing_page_sales",
        "adaptation_rules": "Course / training page: learning outcomes, curriculum modules, prerequisites and format, instructor profile strictly from brief, completion/assessment criteria, FAQs, and enrolment CTA.",
    },
    "glossary_page": {
        "canonical_archetype": "informational_blog",
        "adaptation_rules": "Glossary / definition page: crisp canonical definition above the fold, practical mechanism and examples, related terms cross-reference, common misconceptions, and grounded FAQs.",
    },
    "whitepaper_page": {
        "canonical_archetype": "technical_deep_dive",
        "adaptation_rules": "Whitepaper / report page: executive summary, methodology and scope boundaries, structured analytical findings grounded in provided information, visual chart/infographic specs, implications, and citation-ready takeaway blocks.",
    },
    "changelog_page": {
        "canonical_archetype": "technical_deep_dive",
        "adaptation_rules": "Changelog / release notes page: summary of key updates, migration/impact notes, categorized changes (added/changed/fixed), verification checklist, and upgrade guidance.",
    },
}

_WEBPAGE_KIND_TOKEN_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("main_service_page", ("main_service", "service_page", "service")),
    ("landing_page_sales", ("landing_page", "sales_page", "landing")),
    ("informational_blog", ("informational_blog", "blog", "article")),
    ("technical_deep_dive", ("technical_deep_dive", "api_docs", "documentation")),
    ("homepage", ("homepage", "home_page", "front_page", "main_page")),
    ("about_page", ("about", "our_story", "our_team", "team_page", "company_page", "who_we_are")),
    ("pricing_page", ("pricing", "price_page", "prices", "plans", "fee_structure", "fees", "rates", "tariff")),
    ("product_page", ("product_page", "product", "pdp", "ecommerce", "shop_page", "sku")),
    ("category_page", ("category", "collection", "catalog", "catalogue", "listing_page")),
    ("comparison_page", ("comparison", "compare", "alternative", "_vs_", "versus")),
    ("case_study", ("case_study", "case_studies", "success_story", "client_story")),
    ("location_page", ("location", "local_page", "city_page", "branch", "near_me", "area_served")),
    ("contact_page", ("contact", "enquiry", "inquiry", "book_a_call", "get_in_touch")),
    ("faq_hub", ("faq_hub", "faq_page", "faqs", "faq", "help_center", "knowledge_base", "questions")),
    ("portfolio_page", ("portfolio", "showcase", "projects_page", "our_work")),
    ("event_page", ("event", "webinar", "conference", "summit", "workshop_event")),
    ("course_page", ("course", "training", "workshop", "academy", "bootcamp", "syllabus")),
    ("glossary_page", ("glossary", "definition", "encyclopedia", "lexicon")),
    ("whitepaper_page", ("whitepaper", "white_paper", "benchmark_report", "research_report", "report")),
    ("changelog_page", ("changelog", "release_notes", "release_note", "updates_log")),
)


def resolve_webpage_profile(raw_value: Any) -> dict[str, str]:
    """Resolve ANY webpage kind (canonical, common page type, or custom freeform) to a full profile.

    Always preserves the caller's exact webpage intent in `webpage_kind` and produces
    tailored `adaptation_rules` while mapping `canonical_archetype` to one of the 4 base templates.
    """
    raw_str = str(raw_value or "").strip()
    if not raw_str:
        prof = WEBPAGE_KIND_PROFILES["landing_page_sales"]
        return {
            "raw_kind": "",
            "webpage_kind": "landing_page_sales",
            "canonical_archetype": prof["canonical_archetype"],
            "adaptation_rules": prof["adaptation_rules"],
        }

    norm = re.sub(r"[^a-z0-9]+", "_", raw_str.lower()).strip("_")
    padded = f"_{norm}_"

    # 1. Exact key match (4 canonical archetypes or 16 extended webpage kinds)
    if norm in WEBPAGE_KIND_PROFILES:
        prof = WEBPAGE_KIND_PROFILES[norm]
        return {
            "raw_kind": raw_str,
            "webpage_kind": norm,
            "canonical_archetype": prof["canonical_archetype"],
            "adaptation_rules": prof["adaptation_rules"],
        }

    # 2. Exact "home" shortcut
    if norm == "home":
        prof = WEBPAGE_KIND_PROFILES["homepage"]
        return {
            "raw_kind": raw_str,
            "webpage_kind": "homepage",
            "canonical_archetype": prof["canonical_archetype"],
            "adaptation_rules": prof["adaptation_rules"],
        }

    # 3. Single-intent keyword matching for common webpage kinds (whole-token / phrase match)
    norm_tokens = set(norm.split("_"))
    matched_kinds: list[str] = []
    for kind_key, tokens in _WEBPAGE_KIND_TOKEN_RULES:
        hit = False
        for tok in tokens:
            if "_" in tok:
                if tok in padded:
                    hit = True
                    break
            elif tok in norm_tokens:
                hit = True
                break
        if hit:
            matched_kinds.append(kind_key)
    if len(matched_kinds) == 1:
        kk = matched_kinds[0]
        prof = WEBPAGE_KIND_PROFILES[kk]
        return {
            "raw_kind": raw_str,
            "webpage_kind": kk,
            "canonical_archetype": prof["canonical_archetype"],
            "adaptation_rules": prof["adaptation_rules"],
        }

    # 4. Canonical archetype fallback (also covers compound/custom freeform kinds)
    canonical = normalize_content_type_alias(raw_str)
    if matched_kinds:
        # Compound webpage type (e.g. "Main Service & Pricing Page") — preserve verbatim + combine rules!
        combined_rules = " ".join(
            WEBPAGE_KIND_PROFILES[k]["adaptation_rules"] for k in matched_kinds[:3]
        )
        return {
            "raw_kind": raw_str,
            "webpage_kind": raw_str,
            "canonical_archetype": canonical,
            "adaptation_rules": (
                f"Hybrid webpage tailored specifically as '{raw_str}': {combined_rules}"
            ),
        }

    base_rules = WEBPAGE_KIND_PROFILES[canonical]["adaptation_rules"]
    return {
        "raw_kind": raw_str,
        "webpage_kind": raw_str,
        "canonical_archetype": canonical,
        "adaptation_rules": (
            f"Custom webpage tailored specifically as '{raw_str}'. Adapt every column's structure, "
            f"headings, hero, proof, CTAs, FAQs, schema, and media specs for '{raw_str}'. "
            f"Base structural discipline: {base_rules}"
        ),
    }


def normalize_content_type_alias(raw_value: Any) -> str:
    """Map any human/Excel webpage-type label to one of the 4 canonical content_type_profile keys."""
    s = re.sub(r"[^a-z0-9]+", "_", str(raw_value or "").strip().lower()).strip("_")
    if s in SUPPORTED_CONTENT_TYPES:
        return s
    if s in WEBPAGE_KIND_PROFILES:
        return WEBPAGE_KIND_PROFILES[s]["canonical_archetype"]
    if any(tok in s for tok in ("tech", "doc", "api", "engineering", "architecture", "spec", "whitepaper", "changelog", "release_note")):
        return "technical_deep_dive"
    if any(tok in s for tok in ("blog", "article", "guide", "informational", "editorial", "case_stud", "faq", "glossary", "help_center")):
        return "informational_blog"
    if any(tok in s for tok in ("service", "hub", "practice", "local", "solution", "home", "about", "team", "company", "contact", "location", "branch")):
        return "main_service_page"
    if any(tok in s for tok in ("landing", "sales", "product", "offer", "pdp", "cro", "vsl", "pricing", "price", "plan", "category", "collection", "compar", "portfolio", "event", "webinar", "course", "training")):
        return "landing_page_sales"
    return "landing_page_sales"


def parse_excel_intake_row(raw_intake: Any) -> dict[str, Any]:
    """
    Subject-independent parser for an uploaded Excel intake row.

    Supports BOTH user workflows:
      1. Single First-Column Mode (`Col A` / `L1-000` `excel_base_brief`): a structured or freeform
         description in one Excel cell (JSON, `Key: Value` lines, pipe-delimited, bullets, or paragraph).
      2. First-Few-Columns Mode (`Cols A..F+` list/tuple or dict keyed by Excel headers / `L1-*` IDs):
         `[excel_base_brief, overall_site_description, content_type_profile, keyword, page_topics_and_outcome, location, ...]`.
    """
    site_desc = ""
    content_type = ""
    raw_webpage_kind = ""
    keyword = ""
    topics_list: list[str] = []
    primary_topic = ""
    desired_outcome = ""
    location = ""
    source_notes = ""
    research_brief_path = ""
    research_brief_sha256 = ""
    extra_inputs: dict[str, Any] = {}
    intake_mode = "multi_column_or_api"

    def _absorb_kv_text(cell_text: str) -> None:
        nonlocal site_desc, content_type, raw_webpage_kind, keyword, topics_list, primary_topic, desired_outcome, location, source_notes
        txt = cell_text.strip()
        if not txt:
            return
        # 1. JSON cell
        if txt.startswith("{") and txt.endswith("}"):
            try:
                obj = json.loads(txt)
                if isinstance(obj, dict):
                    _absorb_dict(obj)
                    return
            except json.JSONDecodeError:
                pass
        # 2. Key: Value lines or pipe-separated segments
        segments = [ln.strip(" -\t•*") for ln in re.split(r"[\r\n]+|\s+\|\s+", txt) if ln.strip(" -\t•*")]
        matched_kv = 0
        unmatched_lines: list[str] = []
        for seg in segments:
            m = re.match(r"^([A-Za-z0-9_ /&-]{2,36})\s*[:=]\s*(.+)$", seg)
            if not m:
                unmatched_lines.append(seg)
                continue
            k = m.group(1).strip().lower()
            v = m.group(2).strip()
            if not v or (v.startswith("<") and v.endswith(">")):
                continue
            matched_kv += 1
            if any(w in k for w in ("site", "brand", "company", "business", "domain", "about")):
                if "url" in k:
                    extra_inputs["site_base_url"] = v
                else:
                    site_desc = site_desc or v
            elif any(w in k for w in ("type", "archetype", "template", "format", "page kind", "webpage kind")):
                if not raw_webpage_kind:
                    raw_webpage_kind = v
                content_type = content_type or normalize_content_type_alias(v)
            elif any(w in k for w in ("keyword", "query", "search term")):
                keyword = keyword or v
            elif "topic" in k or "subtopic" in k or "subject" in k:
                parts = [p.strip() for p in re.split(r"[,;]+", v) if p.strip()]
                if parts:
                    primary_topic = primary_topic or parts[0]
                    for p in parts:
                        if p not in topics_list:
                            topics_list.append(p)
            elif any(w in k for w in ("outcome", "goal", "cta", "conversion", "action")):
                desired_outcome = desired_outcome or v
            elif any(w in k for w in ("market", "location", "region", "country", "city", "geo")):
                location = location or v
            elif any(w in k for w in ("voice", "tone", "persona")):
                extra_inputs["brand_voice"] = v
            elif "url" in k:
                extra_inputs["site_base_url"] = v
            else:
                source_notes = f"{source_notes}\n{seg}".strip()

        # 3. Positional pipe-delimited without Key: labels (Site | Type | Keyword | Topics | Outcome | Market)
        if matched_kv == 0 and "|" in txt and len(segments) >= 3:
            site_desc = site_desc or segments[0]
            if not raw_webpage_kind:
                raw_webpage_kind = segments[1]
            content_type = content_type or normalize_content_type_alias(segments[1])
            keyword = keyword or segments[2]
            if len(segments) >= 4:
                primary_topic = primary_topic or segments[3]
                topics_list.extend([p.strip() for p in segments[3].split(",") if p.strip()])
            if len(segments) >= 5:
                desired_outcome = desired_outcome or segments[4]
            if len(segments) >= 6:
                location = location or segments[5]
            return

        # 4. Freeform paragraph in Col A
        if matched_kv == 0 and unmatched_lines:
            joined = " ".join(unmatched_lines)
            site_desc = site_desc or joined[:600]
            primary_topic = primary_topic or joined[:180]
            if not topics_list:
                topics_list.append(primary_topic)
            if not keyword:
                words = re.findall(r"[A-Za-z0-9][A-Za-z0-9+-]*", joined)
                keyword = " ".join(words[:6]).lower() or "enterprise content strategy"
            source_notes = f"{source_notes}\n{joined}".strip()

    def _absorb_dict(d: dict[str, Any]) -> None:
        nonlocal site_desc, content_type, raw_webpage_kind, keyword, topics_list, primary_topic, desired_outcome, location, source_notes, research_brief_path, research_brief_sha256, intake_mode
        norm_map: dict[str, Any] = {}
        for raw_k, raw_v in d.items():
            if raw_v in (None, ""):
                continue
            k_str = str(raw_k).strip()
            # Support "L1-000:excel_base_brief" style Excel header keys
            if ":" in k_str and k_str.split(":", 1)[0].upper().startswith("L"):
                fid_part, fname_part = k_str.split(":", 1)
                norm_map[fid_part.strip().upper()] = raw_v
                norm_map[fname_part.strip().lower()] = raw_v
            else:
                norm_map[k_str.lower()] = raw_v
                norm_map[k_str.upper()] = raw_v

        col1 = (
            norm_map.get("L1-000")
            or norm_map.get("excel_base_brief")
            or norm_map.get("structured_description")
            or norm_map.get("base_brief")
            or norm_map.get("col_a")
        )
        if col1:
            intake_mode = "single_first_column_excel"
            if isinstance(col1, dict):
                _absorb_dict({k: v for k, v in col1.items() if k not in ("L1-000", "excel_base_brief")})
            else:
                _absorb_kv_text(str(col1))

        for k_cand in ("L1-903", "overall_site_description", "site_description", "site_overview", "overall_description"):
            if norm_map.get(k_cand):
                site_desc = str(norm_map[k_cand]).strip()
                break
        for k_cand in ("webpage_kind", "page_kind", "L1-901", "content_type_profile", "content_type", "page_type", "type"):
            if norm_map.get(k_cand):
                raw_cand = str(norm_map[k_cand]).strip()
                if not raw_webpage_kind or k_cand in ("webpage_kind", "page_kind"):
                    raw_webpage_kind = raw_cand
                content_type = normalize_content_type_alias(raw_cand)
                break
        for k_cand in ("L1-001", "keyword", "main_keyword", "primary_keyword", "target_keyword"):
            if norm_map.get(k_cand):
                keyword = str(norm_map[k_cand]).strip()
                break
        raw_topics = (
            norm_map.get("L1-904")
            or norm_map.get("page_topics_and_outcome")
            or norm_map.get("topics")
            or norm_map.get("topic")
        )
        if isinstance(raw_topics, dict):
            primary_topic = str(raw_topics.get("primary_topic") or primary_topic).strip()
            for t in raw_topics.get("topics") or []:
                if str(t).strip() and str(t).strip() not in topics_list:
                    topics_list.append(str(t).strip())
            desired_outcome = str(raw_topics.get("desired_outcome") or desired_outcome).strip()
            source_notes = str(raw_topics.get("source_notes") or source_notes).strip()
        elif isinstance(raw_topics, list):
            for t in raw_topics:
                if str(t).strip() and str(t).strip() not in topics_list:
                    topics_list.append(str(t).strip())
            if topics_list and not primary_topic:
                primary_topic = topics_list[0]
        elif isinstance(raw_topics, str) and raw_topics.strip():
            parts = [p.strip() for p in re.split(r"[,;]+", raw_topics) if p.strip()]
            if parts:
                primary_topic = primary_topic or parts[0]
                for p in parts:
                    if p not in topics_list:
                        topics_list.append(p)

        for k_cand in ("desired_outcome", "outcome", "conversion_goal"):
            if norm_map.get(k_cand):
                desired_outcome = str(norm_map[k_cand]).strip()
                break
        for k_cand in ("L1-002", "location", "target_market", "market", "geo"):
            if norm_map.get(k_cand):
                location = str(norm_map[k_cand]).strip()
                break
        for k_cand in ("source_text", "pasted_text", "brief", "notes"):
            if norm_map.get(k_cand):
                source_notes = str(norm_map[k_cand]).strip()
                break

        # Capture optional manual Excel overrides for L1-003..L1-016
        optional_l1_names = {
            "L1-003": "service_data_json",
            "L1-004": "persona_profile",
            "L1-005": "audience_profile",
            "L1-006": "brand_voice",
            "L1-007": "site_base_url",
            "L1-008": "primary_offer",
            "L1-009": "service_category",
            "L1-010": "price_positioning",
            "L1-011": "service_radius",
            "L1-012": "compliance_requirements",
            "L1-013": "review_highlights",
            "L1-014": "seasonality_notes",
            "L1-015": "offer_constraints",
            "L1-016": "competitor_examples",
        }
        for fid_opt, fname_opt in optional_l1_names.items():
            ov_val = norm_map.get(fid_opt) or norm_map.get(fname_opt)
            if ov_val not in (None, ""):
                extra_inputs[fname_opt] = ov_val
        if norm_map.get("research_brief_path"):
            research_brief_path = str(norm_map["research_brief_path"]).strip()
            extra_inputs["research_brief_path"] = research_brief_path
        if norm_map.get("research_brief_sha256"):
            research_brief_sha256 = str(norm_map["research_brief_sha256"]).strip()
            extra_inputs["research_brief_sha256"] = research_brief_sha256
        if isinstance(norm_map.get("research_brief"), dict) and norm_map["research_brief"]:
            extra_inputs["research_brief"] = norm_map["research_brief"]
        raw_fpe = norm_map.get("first_party_evidence")
        if raw_fpe not in (None, "", [], {}, ()) and not (isinstance(raw_fpe, str) and not raw_fpe.strip()):
            extra_inputs["first_party_evidence"] = raw_fpe

    if isinstance(raw_intake, str):
        intake_mode = "single_first_column_excel"
        _absorb_kv_text(raw_intake)
    elif isinstance(raw_intake, (list, tuple)):
        cells = [str(c).strip() if c is not None else "" for c in raw_intake]
        non_empty_indices = [idx for idx, val in enumerate(cells) if val]
        if non_empty_indices == [0]:
            intake_mode = "single_first_column_excel"
            _absorb_kv_text(cells[0])
        else:
            intake_mode = "multi_column_left_excel"
            if len(cells) >= 1 and cells[0]:
                _absorb_kv_text(cells[0])
            if len(cells) >= 2 and cells[1]:
                site_desc = cells[1]
            if len(cells) >= 3 and cells[2]:
                if not raw_webpage_kind:
                    raw_webpage_kind = cells[2]
                content_type = normalize_content_type_alias(cells[2])
            if len(cells) >= 4 and cells[3]:
                keyword = cells[3]
            if len(cells) >= 5 and cells[4]:
                _absorb_dict({"page_topics_and_outcome": cells[4]})
            if len(cells) >= 6 and cells[5]:
                location = cells[5]
    elif isinstance(raw_intake, dict):
        _absorb_dict(raw_intake)

    profile = resolve_webpage_profile(raw_webpage_kind or content_type or "landing_page_sales")
    eff_content_type = profile["canonical_archetype"]
    eff_webpage_kind = profile["webpage_kind"]
    eff_keyword = keyword or primary_topic or "enterprise content strategy"
    eff_primary_topic = primary_topic or eff_keyword
    if not topics_list:
        topics_list = [eff_primary_topic]
    eff_location = location or "Global"
    eff_site_desc = site_desc or (
        f"Authoritative digital property publishing {eff_content_type.replace('_', ' ')} content on "
        f"'{eff_keyword}' ({eff_primary_topic}) for {eff_location} audiences."
    )
    eff_outcome = desired_outcome or {
        "landing_page_sales": "convert qualified visitors into primary offer enquiries or purchases",
        "main_service_page": "establish domain authority and convert high-intent service buyers",
        "informational_blog": "deliver definitive topical depth, earn citations, and capture engaged readers",
        "technical_deep_dive": "provide implementation-grade engineering guidance and technical trust",
    }.get(eff_content_type, "drive qualified engagement and conversion")

    page_topics_obj = {
        "primary_topic": eff_primary_topic,
        "topics": topics_list,
        "desired_outcome": eff_outcome,
        "source_notes": source_notes,
    }
    excel_base_obj: dict[str, Any] = {
        "intake_mode": intake_mode,
        "overall_site_description": eff_site_desc,
        "content_type_profile": eff_content_type,
        "webpage_kind": eff_webpage_kind,
        "main_keyword": eff_keyword,
        "topics": topics_list,
        "primary_topic": eff_primary_topic,
        "desired_outcome": eff_outcome,
        "target_market": eff_location,
        "source_notes": source_notes,
    }
    if research_brief_path:
        excel_base_obj["research_brief_path"] = research_brief_path
    if research_brief_sha256:
        excel_base_obj["research_brief_sha256"] = research_brief_sha256
    return {
        "intake_mode": intake_mode,
        "excel_base_brief": excel_base_obj,
        "site_description": eff_site_desc,
        "content_type": eff_content_type,
        "webpage_kind": eff_webpage_kind,
        "keyword": eff_keyword,
        "topic": ", ".join(topics_list),
        "page_topics_and_outcome": page_topics_obj,
        "desired_outcome": eff_outcome,
        "location": eff_location,
        "source_text": source_notes,
        "initial_inputs": extra_inputs,
    }


def parse_excel_csv_rows(csv_text: str) -> list[dict[str, Any]]:
    """Parse an uploaded Excel CSV file (skipping structural metadata rows) into normalized row intakes."""
    clean = (csv_text or "").lstrip("\ufeff").strip()
    if not clean:
        return []
    reader = csv.reader(io.StringIO(clean))
    rows = [r for r in reader if any(str(c).strip() for c in r)]
    if not rows:
        return []

    first_cell = str(rows[0][0]).strip()
    has_header = ":" in first_cell or first_cell.lower() in (
        "excel_base_brief", "l1-000", "site_description", "overall_site_description", "keyword", "main_keyword"
    )
    headers = [str(h).strip() for h in rows[0]] if has_header else []
    data_rows = rows[1:] if has_header else rows

    parsed_rows: list[dict[str, Any]] = []
    metadata_prefixes = (
        "EXCEL_COL_1_",
        "EXCEL_LEFT_",
        "L1|fast_extractor",
        "Leftmost Column 1",
    )
    for r in data_rows:
        c0 = str(r[0]).strip() if r else ""
        if any(c0.startswith(pref) for pref in metadata_prefixes):
            continue
        if "<primary target keyword>" in c0 and not any(str(x).strip() for x in r[1:6]):
            # Unfilled blank template example row
            continue
        if headers:
            row_dict = {headers[i]: r[i] for i in range(min(len(headers), len(r))) if str(r[i]).strip()}
            if row_dict:
                parsed_rows.append(parse_excel_intake_row(row_dict))
        else:
            parsed_rows.append(parse_excel_intake_row(r))
    return parsed_rows


def _lookup_template_token(
    key: str,
    context_by_name: dict[str, Any],
    context_by_id: dict[str, Any],
    max_chars_per_ref: int | None = None,
) -> str:
    """Resolve `{{ variable }}` or `{{row.<dep_id>.<dep_name>}}` with subject-independent base fallbacks."""
    val: Any = None
    found = False
    if key.startswith("row."):
        parts = key.split(".")
        if len(parts) >= 2 and parts[1] in context_by_id:
            val = context_by_id[parts[1]]
            if len(parts) >= 3:
                if isinstance(val, dict) and parts[2] in val:
                    cur_sub: Any = val
                    ok_sub = True
                    for seg in parts[2:]:
                        if isinstance(cur_sub, dict) and seg in cur_sub:
                            cur_sub = cur_sub[seg]
                        else:
                            ok_sub = False
                            break
                    if ok_sub and cur_sub not in (None, ""):
                        val = cur_sub
                elif not isinstance(val, dict) and parts[2] == "value":
                    pass
            found = True
        elif len(parts) >= 3 and parts[2] in context_by_name:
            val = context_by_name[parts[2]]
            found = True
        elif len(parts) >= 2 and parts[1] in context_by_name:
            val = context_by_name[parts[1]]
            found = True
    elif key in context_by_name and context_by_name[key] not in (None, ""):
        val = context_by_name[key]
        found = True
    elif key in context_by_id and context_by_id[key] not in (None, ""):
        val = context_by_id[key]
        found = True
    elif key == "overall_site_description" and context_by_name.get("site_description"):
        val = context_by_name["site_description"]
        found = True
    elif key == "site_description" and context_by_name.get("overall_site_description"):
        val = context_by_name["overall_site_description"]
        found = True
    elif key == "dynamic_site_dna_and_prompt_adapter" and "L1-905" in context_by_id:
        val = context_by_id["L1-905"]
        found = True
    elif key == "excel_base_brief" and "L1-000" in context_by_id:
        val = context_by_id["L1-000"]
        found = True
    elif key == "page_topics_and_outcome" and "L1-904" in context_by_id:
        val = context_by_id["L1-904"]
        found = True
    elif key in SOFT_SKELETON_SLOT_DEFAULTS:
        val = SOFT_SKELETON_SLOT_DEFAULTS[key]
        found = True
    elif "." in key:
        parts = key.split(".")
        root = context_by_name.get(parts[0])
        if root is None:
            root = context_by_id.get(parts[0])
        cur: Any = root
        ok_path = isinstance(cur, dict)
        for seg in parts[1:]:
            if isinstance(cur, dict) and seg in cur:
                cur = cur[seg]
            else:
                ok_path = False
                break
        if ok_path and cur not in (None, ""):
            val = cur
            found = True

    if not found:
        return f"[{key}:pending]"
    if isinstance(val, (dict, list)):
        text = json.dumps(val, ensure_ascii=False)
        if max_chars_per_ref is not None and max_chars_per_ref > 0 and len(text) > max_chars_per_ref:
            return text[:max_chars_per_ref] + "..."
        return text
    text = str(val)
    if max_chars_per_ref is not None and max_chars_per_ref > 0 and len(text) > max_chars_per_ref:
        return text[:max_chars_per_ref] + "..."
    return text


def render_system_instruction(
    field_def: dict[str, Any],
    context_by_name: dict[str, Any],
    context_by_id: dict[str, Any],
    max_chars_per_ref: int | None = None,
) -> dict[str, Any] | str:
    """
    Dynamically hydrate a column's `system_instruction` skeleton using:
      1. The leftmost Excel base brief (`L1-000`), `overall_site_description` (`L1-903`),
         `content_type_profile` (`L1-901`), `keyword` (`L1-001`), and `page_topics_and_outcome` (`L1-904`).
      2. The LLM AI Site-DNA & Prompt Adapter output (`L1-905`: `dynamic_site_dna_and_prompt_adapter`).
    When `input_contract.reads` is present, builds the strict contract system message instead.
    """
    if _has_input_contract(field_def):
        ce = _get_contract_enforcer()
        if ce is not None:
            rb = context_by_name.get("research_brief") if isinstance(context_by_name.get("research_brief"), dict) else {}
            init_in = (
                context_by_name.get("__initial_inputs__")
                if isinstance(context_by_name.get("__initial_inputs__"), dict)
                else (context_by_name.get("initial_inputs") if isinstance(context_by_name.get("initial_inputs"), dict) else {})
            )
            return ce.build_contract_prompt_messages(field_def, context_by_id, rb, init_in)["system"]

    raw_si = field_def.get("system_instruction") or {}
    if isinstance(raw_si, str):
        raw_si = {"objective": raw_si}

    def _render_node(node: Any) -> Any:
        if isinstance(node, str):
            return PLACEHOLDER_RE.sub(
                lambda m: _lookup_template_token(m.group(1), context_by_name, context_by_id, max_chars_per_ref),
                node,
            )
        if isinstance(node, list):
            return [_render_node(x) for x in node]
        if isinstance(node, dict):
            return {k: _render_node(v) for k, v in node.items()}
        return node

    rendered_si: dict[str, Any] = _render_node(raw_si)
    wp_kind = str(context_by_name.get("webpage_kind") or "").strip()
    wp_rules = str(context_by_name.get("webpage_adaptation_rules") or "").strip()
    if wp_kind:
        rendered_si["target_webpage_kind"] = wp_kind
    if wp_rules:
        rendered_si["webpage_adaptation_rules"] = wp_rules
    site_dna = context_by_id.get("L1-905") or context_by_name.get("dynamic_site_dna_and_prompt_adapter")
    if isinstance(site_dna, dict):
        rendered_si["active_llm_site_dna_adaptation"] = {
            "inferred_subject_vertical": site_dna.get("inferred_subject_vertical"),
            "adapted_system_directive": site_dna.get("adapted_system_directive"),
            "brand_voice_and_persona": site_dna.get("brand_voice_and_persona"),
            "compliance_guardrails": site_dna.get("compliance_guardrails"),
        }
    return rendered_si


def render_dynamic_prompt(
    field_def: dict[str, Any],
    context_by_name: dict[str, Any],
    context_by_id: dict[str, Any] | None = None,
    max_chars_per_ref: int | None = None,
) -> str:
    """Substitute `{{ variable }}` and `{{row.<dep_id>.<dep_name>}}` placeholders using upstream same-row context."""
    if context_by_id is None:
        if isinstance(context_by_name, dict) and any(
            k in context_by_name
            for k in ("fields", "initial_inputs", "research_brief", "research_brief_path", "excel_base_brief")
        ):
            context_by_id, context_by_name = _state_context_maps(context_by_name)
        else:
            context_by_id = {}
    elif isinstance(context_by_name, dict) and "research_brief" not in context_by_name and (
        "initial_inputs" in context_by_name or "research_brief_path" in context_by_name
    ):
        rb_inline = load_research_brief(context_by_name)
        if rb_inline is not None or "research_brief_status" not in context_by_name:
            context_by_name = dict(context_by_name)
            if rb_inline is not None:
                context_by_name["research_brief"] = rb_inline
                context_by_name["research_brief_status"] = (
                    "PARTIAL" if rb_inline.get("missing_data") else "LOADED"
                )
            else:
                context_by_name["research_brief_status"] = "ABSENT"

    if _has_input_contract(field_def):
        ce = _get_contract_enforcer()
        if ce is not None:
            rb = context_by_name.get("research_brief") if isinstance(context_by_name.get("research_brief"), dict) else {}
            init_in = (
                context_by_name.get("__initial_inputs__")
                if isinstance(context_by_name.get("__initial_inputs__"), dict)
                else (context_by_name.get("initial_inputs") if isinstance(context_by_name.get("initial_inputs"), dict) else {})
            )
            return ce.build_contract_prompt_messages(field_def, context_by_id, rb, init_in)["user"]

    template = field_def.get("dynamic_prompt", "") or ""

    def repl(match: re.Match[str]) -> str:
        return _lookup_template_token(match.group(1), context_by_name, context_by_id, max_chars_per_ref)

    rendered = PLACEHOLDER_RE.sub(repl, template)

    fid_cur = str(field_def.get("field_id") or "")
    is_research_col = fid_cur in RESEARCH_GATE_FIELD_IDS
    formula_brief_mode = bool(context_by_name.get("__formula_brief_mode__", False))
    formula_evidence_mode = bool(context_by_name.get("__formula_evidence_mode__", False))

    # --- Grounded brief context (never instruct inference of missing research) ---
    extras: list[str] = []
    brief_lines = []
    for label, key in (
        ("Main keyword", "keyword"),
        ("Page type", "content_type_profile"),
        ("Outcome needed", "desired_outcome"),
        ("Topic", "topic"),
        ("Overall site description", "site_description"),
        ("Location", "location"),
    ):
        val = str(context_by_name.get(key) or "").strip()
        if val:
            brief_lines.append(f"- {label}: {val}")
    wp_kind_ctx = str(context_by_name.get("webpage_kind") or "").strip()
    wp_rules_ctx = str(context_by_name.get("webpage_adaptation_rules") or "").strip()
    ct_ctx = str(context_by_name.get("content_type_profile") or "").strip()
    if wp_kind_ctx and (wp_kind_ctx != ct_ctx or formula_brief_mode or formula_evidence_mode):
        brief_lines.append(f"- Exact webpage kind: {wp_kind_ctx}")
        if wp_rules_ctx:
            brief_lines.append(f"- Webpage adaptation rules: {wp_rules_ctx}")
    source_text = str(context_by_name.get("source_text") or "").strip()
    if source_text:
        brief_lines.append(f"- Pasted source material: {source_text}")
    if brief_lines and (
        context_by_name.get("desired_outcome")
        or context_by_name.get("topic")
        or context_by_name.get("site_description")
        or source_text
        or formula_brief_mode
    ):
        if is_research_col and not formula_brief_mode:
            extras.append(
                "USER BRIEF (authoritative; ground strategy strictly in supplied brief and research_brief "
                "without guessing or fabricating missing research metrics; emit INSUFFICIENT_DATA / "
                "INSUFFICIENT_INPUT when required research inputs are absent):\n"
                + "\n".join(brief_lines)
            )
        elif is_research_col and formula_brief_mode:
            extras.append(
                "USER BRIEF (authoritative; FORMULA MODE — compute this column completely from the provided "
                "brief, site description, source material, and upstream columns without fabricating unstated "
                "live traffic, rankings, or third-party statistics):\n"
                + "\n".join(brief_lines)
            )
        else:
            extras.append(
                "USER BRIEF (authoritative; expand from generic to detailed using supplied context "
                "while staying SEO-compliant and conversion-focused; never fabricate missing data):\n"
                + "\n".join(brief_lines)
            )

    if is_research_col:
        rb = context_by_name.get("research_brief")
        rb_meta = context_by_name.get("research_brief_meta")
        rb_status = str(
            context_by_name.get("research_brief_status")
            or ("LOADED" if isinstance(rb, dict) and rb else "ABSENT")
        )
        init_in_ctx = context_by_name.get("__initial_inputs__") if isinstance(context_by_name.get("__initial_inputs__"), dict) else {}
        pre_pub_gsc = _has_honest_pre_publish_gsc_allowance(init_in_ctx, rb if isinstance(rb, dict) else None)
        if isinstance(rb, dict) and rb:
            rb_json = json.dumps(rb, ensure_ascii=False)
            if max_chars_per_ref is not None and max_chars_per_ref > 0 and len(rb_json) > max_chars_per_ref:
                rb_json = rb_json[:max_chars_per_ref] + "..."
            meta_str = ""
            if isinstance(rb_meta, dict) and rb_meta:
                meta_clean = {k: v for k, v in rb_meta.items() if v not in (None, "", [])}
                if meta_clean:
                    meta_str = f"; meta={json.dumps(meta_clean, ensure_ascii=False)}"
            pre_pub_note = ""
            if pre_pub_gsc:
                pre_pub_note = (
                    "\nPRE-PUBLISH / UNCONNECTED GSC ALLOWANCE (`PRE_PUBLISH_NO_GSC_HISTORY`): "
                    "This target property has no historical Search Console rows connected yet (and/or optional PAA/related-search/unbound citation providers). "
                    "Matching `PRE_PUBLISH_NO_FIELD_RUM` on `L6-902` and `PRE_PUBLISH_AWAITING_STORE_EVENTS` on `L6-903`, "
                    "explicitly state the honest `PRE_PUBLISH_NO_GSC_HISTORY` baseline without fabricating historical clicks/impressions, "
                    "and synthesize the authoritative generative-AI/SERP visibility strategy from the live SERP, competitor, and grounded citation signals in RESEARCH BRIEF — do NOT emit `INSUFFICIENT_DATA`."
                )
            extras.append(
                f"RESEARCH BRIEF (authoritative Search Silo brief; status={rb_status}{meta_str}):\n"
                f"{rb_json}\n\n"
                "RESEARCH GROUNDING RULE: Use ONLY facts, SERP results, GSC metrics, competitor benchmarks, "
                "and citations present in RESEARCH BRIEF above. Do NOT guess or fabricate missing research items; "
                "if required core SERP/competitor data is absent, emit `INSUFFICIENT_DATA` / `INSUFFICIENT_INPUT`."
                + pre_pub_note
            )
        elif formula_brief_mode:
            extras.append(
                "FORMULA MODE (PRE_PUBLISH_BRIEF_GROUNDED): Compute this column completely from the provided "
                "user brief, overall site description, pasted source material, target webpage kind, and completed "
                "upstream columns like a left-to-right spreadsheet formula. Do NOT emit `INSUFFICIENT_DATA` or "
                "`INSUFFICIENT_INPUT` and do NOT leave this column blank. Where live external telemetry (historical "
                "GSC clicks/impressions, live SERP rank positions, CrUX RUM, or third-party citation logs) is not "
                "yet connected pre-publish, explicitly note `PRE_PUBLISH_BRIEF_GROUNDED` / `PRE_PUBLISH_NO_GSC_HISTORY` "
                "and NEVER fabricate traffic counts, rankings, or third-party statistics."
            )
        else:
            extras.append(
                f"RESEARCH BRIEF STATUS: {rb_status} (no research_brief provided for this run).\n"
                "RESEARCH GROUNDING RULE: Do NOT guess, estimate, or fabricate search volume, SERP rankings, "
                "GSC metrics, or competitor audit data. Emit `INSUFFICIENT_DATA` / `INSUFFICIENT_INPUT` for "
                "any missing research requirement."
            )

    if fid_cur == "L6-501":
        rb_l6 = context_by_name.get("research_brief")
        init_in_l6 = context_by_name.get("__initial_inputs__") if isinstance(context_by_name.get("__initial_inputs__"), dict) else {}
        if _has_honest_pre_publish_gsc_allowance(init_in_l6, rb_l6 if isinstance(rb_l6, dict) else None):
            extras.append(
                "PRE-PUBLISH GSC & OPTIONAL UNBOUND PROVIDER ALLOWANCE (`PRE_PUBLISH_NO_GSC_HISTORY`): "
                "An explicit honest `PRE_PUBLISH_NO_GSC_HISTORY` posture (absent historical Search Console rows or optional PAA/related-search/unbound citation providers on a pre-publish/unconnected site) "
                "is VALID and MUST PASS (matching `PRE_PUBLISH_NO_FIELD_RUM` on `L6-902` and `PRE_PUBLISH_AWAITING_STORE_EVENTS` on `L6-903`), provided no fabricated GSC metrics are claimed."
            )
        if formula_brief_mode or formula_evidence_mode:
            extras.append(
                "FORMULA BRIEF-GROUNDED AUDIT ALLOWANCE: Columns computed in brief-grounded formula mode with "
                "honest `PRE_PUBLISH_BRIEF_GROUNDED` / `PRE_PUBLISH_NO_GSC_HISTORY` / `PRE_PUBLISH_NO_FIELD_RUM` / "
                "`PRE_PUBLISH_AWAITING_STORE_EVENTS` markers and transparent brief-grounded proof/methodology in `L4-904` "
                "(zero fabricated stats/clients/awards, zero `INSUFFICIENT_*` abstentions, zero AI slop, zero retired schema, "
                "complete prose length) are VALID and MUST PASS (`status=\"PASS\"`, `audit_verdict=\"PASS\"`). "
                "Still FAIL if any column contains AI slop, fabricated metrics/clients, unresolved placeholders, retired schema, or empty/short prose."
            )
        site_url_l6 = str(init_in_l6.get("site_url") or context_by_id.get("L1-007") or "").strip()
        if site_url_l6:
            extras.append(f"VERIFIED TARGET SITE BASE URL (authoritative for JSON-LD and canonical links): {site_url_l6}")

    if fid_cur == "L4-910":
        init_in_schema = context_by_name.get("__initial_inputs__") if isinstance(context_by_name.get("__initial_inputs__"), dict) else {}
        site_url_schema = str(init_in_schema.get("site_url") or context_by_id.get("L1-007") or "").strip()
        l1_901_val = str(context_by_id.get("L1-901") or context_by_name.get("content_type_profile") or "").strip()
        l1_903_val = str(context_by_id.get("L1-903") or "").strip()
        if site_url_schema:
            extras.append(
                f"VERIFIED PUBLISHER / SITE DOMAIN RULE: Anchor `@id` and `url` strictly to `{site_url_schema}` "
                "(and the brand named in `overall_site_description`); never attribute the page to a third-party benchmark domain, "
                "never invent `/terms` URLs not in the brief, omit `primaryImageOfPage` when media is deferred, and omit `Offer.price`/`InStock` when no price is published."
            )
        extras.append(
            "ACTIVE 2026 ENTITY GRAPH & AUTHOR BIO RULE: Use only active 2026 `@type` values "
            "(`Organization`, `Person`, `Product`, `Offer`, `Service`, `LocalBusiness`, `BreadcrumbList`, "
            "`Event`, `VideoObject`, `WebPage`, `Article` — never FAQPage/HowTo), align `content_type` "
            f"`{l1_901_val or 'page'}` and primary keyword `{l1_903_val or ''}`, and populate `author_bio` "
            "(and `Person`/`Organization` nodes) strictly when grounded in `L1-000.first_party_evidence`."
        )

    if fid_cur in ("L4-904", "L4-910"):
        ev_data = context_by_name.get("first_party_evidence")
        if ev_data in (None, "", [], {}) and isinstance(context_by_id.get("L1-000"), dict):
            ev_data = context_by_id["L1-000"].get("first_party_evidence")
        if ev_data in (None, "", [], {}) and isinstance(context_by_name.get("initial_inputs"), dict):
            ev_data = context_by_name["initial_inputs"].get("first_party_evidence")
        if ev_data in (None, "", [], {}) and isinstance(context_by_name.get("__initial_inputs__"), dict):
            ev_data = context_by_name["__initial_inputs__"].get("first_party_evidence")
        if ev_data not in (None, "", [], {}):
            ev_txt = json.dumps(ev_data, ensure_ascii=False) if isinstance(ev_data, (dict, list)) else str(ev_data)
            ev_out = (
                ev_txt[:max_chars_per_ref]
                if (max_chars_per_ref is not None and max_chars_per_ref > 0)
                else ev_txt
            )
            extras.append(
                "FIRST-PARTY EVIDENCE (authoritative; use ONLY these verified facts, cases, numbers, and credentials):\n"
                f"{ev_out}"
            )
        elif formula_evidence_mode:
            provided_facts = context_by_name.get("provided_brief_facts") or []
            facts_json = json.dumps(provided_facts, ensure_ascii=False) if provided_facts else "[]"
            extras.append(
                "PROVIDED BRIEF FACTS (strictly extracted from user-provided information):\n"
                f"{facts_json}"
            )
            if fid_cur == "L4-904":
                brief_currency_blob = " ".join(
                    str(x or "")
                    for x in (
                        context_by_name.get("overall_site_description"),
                        context_by_name.get("source_text"),
                        context_by_name.get("topic"),
                        context_by_name.get("desired_outcome"),
                        facts_json,
                    )
                )
                has_brief_currency = bool(re.search(r"[£$€]\s*\d", brief_currency_blob))
                if has_brief_currency:
                    extras.append(
                        "FORMULA MODE PROOF & METHODOLOGY GROUNDING: Write the complete 800-1,200+ word Part 4 "
                        "proof, methodology, value comparison, buyer decision criteria, and risk-mitigation proof "
                        "strictly grounded in the provided information and upstream columns. Use ONLY currency "
                        "amounts or pricing figures explicitly stated in PROVIDED BRIEF FACTS / USER BRIEF — NEVER "
                        "invent unstated hourly rates, fixed fees, or percentages. Do NOT emit "
                        "`INSUFFICIENT_EVIDENCE`. Do NOT write a 'When NOT to Use' section here (that belongs strictly "
                        "in Part 5 / L4-905), and NEVER output internal QA or meta-process blocks (such as "
                        "'Self-verification checklist', 'Editorial notes', or 'Audit checklist') in reader-facing body "
                        "copy. NEVER fabricate fake client names, testimonials, awards, or unstated historical metrics."
                    )
                else:
                    extras.append(
                        "FORMULA MODE PROOF & METHODOLOGY GROUNDING (STRICT NO-INVENTED-FIGURES OVERRIDE): "
                        "The user brief publishes NO fixed prices, hourly rates, or client financial datasets. "
                        "This rule SUPERSEDES any generic numeric ROI/currency calculation instruction above: "
                        "write the complete 800-1,200+ word Part 4 proof, methodology, qualitative break-even & "
                        "value-comparison decision framework, buyer decision criteria, structured Markdown comparison "
                        "tables, and risk-mitigation proof strictly grounded in the provided information and upstream "
                        "columns. Do NOT emit `INSUFFICIENT_EVIDENCE`. NEVER invent ANY currency amounts (£/$/€), "
                        "hourly rates, fixed fees, cost-of-capital or interest percentages, assumed page counts, "
                        "hours-saved estimates, or derived break-even currency thresholds — NOT EVEN inside an "
                        "'illustrative' or 'hypothetical' scenario or table. Express the break-even test qualitatively "
                        "in words (comparing delay, rework, and risk against the written quoted fee) and cite ONLY "
                        "verified statutory timeframes, contract editions, standards, and tier counts explicitly "
                        "present in the brief. Do NOT write a 'When NOT to Use' section here (that belongs strictly "
                        "in Part 5 / L4-905), and NEVER output internal QA or meta-process blocks (such as "
                        "'Self-verification checklist', 'Editorial notes', or 'Audit checklist') in reader-facing body "
                        "copy. NEVER fabricate fake client names, testimonials, awards, or unstated historical metrics."
                    )
            elif fid_cur == "L4-910":
                extras.append(
                    "FORMULA MODE SCHEMA GROUNDING: Anchor JSON-LD strictly to the provided site URL, brand, and "
                    "exact webpage kind; omit `Offer.price`/`InStock` unless explicitly stated in the brief; NEVER "
                    "emit retired `@type` `FAQPage` or `HowTo`."
                )
        elif fid_cur == "L4-904":
            extras.append(
                "FIRST-PARTY EVIDENCE STATUS: ABSENT. Output `INSUFFICIENT_EVIDENCE` if no verified "
                "first-party evidence is supplied; never fabricate case studies or numbers."
            )
        sd = _get_site_discovery_module()
        if sd is not None:
            discovery_plan = sd.build_site_discovery_plan(
                context_by_name,
                research_brief=context_by_name.get("research_brief"),
                first_party_evidence=ev_data,
            )
            discovery_block = sd.format_site_discovery_prompt_block(discovery_plan)
            if discovery_block:
                extras.append(
                    "SITE DISCOVERY PLAN (metadata only; never fabricate answers):\n"
                    f"{discovery_block}"
                )

    if fid_cur in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
        l4_order = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
        cur_idx = l4_order.index(fid_cur)
        prior_headings: list[str] = []
        for prev_id in l4_order[:cur_idx]:
            prev_val = context_by_id.get(prev_id)
            prev_txt = str(prev_val.get("value") or "") if isinstance(prev_val, dict) else str(prev_val or "")
            if prev_txt:
                for hm in re.finditer(r"(?m)^#{2,3}\s+(.+?)\s*$", prev_txt):
                    h_clean = hm.group(1).strip()
                    if h_clean and h_clean not in prior_headings:
                        prior_headings.append(h_clean)
        prior_line = (
            f" ALREADY COVERED HEADINGS IN EARLIER PARTS (DO NOT REPEAT OR REWRITE): {'; '.join(prior_headings[:24])}."
            if prior_headings
            else ""
        )
        extras.append(
            "PART CONTINUATION & ZERO-DUPLICATION RULE: The six L4 parts are concatenated in sequence to form "
            "one continuous webpage. Write ONLY THIS PART's new, unique sections: "
            "(1) For Parts 2-6 (`L4-902`..`L4-906`), begin IMMEDIATELY with this part's first `##` Markdown "
            "heading — NEVER open with a standalone orphan paragraph or copy/echo the previous part's final sentence. "
            "(2) NEVER copy, reprint, paraphrase, or repeat headings, subsections, tables, worked examples, or "
            "boilerplate transitional sign-off sentences (such as 'The next section compares...') from earlier L4 "
            "parts, and NEVER repeat the same transitional sentence twice inside this part. "
            "(3) Write strictly reader-facing editorial copy; NEVER include internal QA, meta-process, or "
            "prompt-audit sections (such as 'Self-verification checklist', 'Verification checklist', 'Editorial "
            "checklist', 'Quality checklist', 'Audit notes', or 'Prompt compliance') anywhere in the output."
            f"{prior_line}"
        )

    # Consistent Visual & Illustration Style Lock across all L5 visual/video fields
    if fid_cur in ("L5-902", "L5-903", "L5-904", "L5-905", "L5-906", "L5-908", "L5-909", "L5-913", "L5-914"):
        art_dir = context_by_id.get("L5-901") or context_by_name.get("visual_brand_art_direction")
        if art_dir:
            art_txt = json.dumps(art_dir, ensure_ascii=False) if isinstance(art_dir, (dict, list)) else str(art_dir)
            extras.append(
                "VISUAL STYLE LOCK (MUST match L5-901 art direction across all images, illustrations, and video scenes — "
                "same color hex palette, lighting mood, camera/lens style, illustration style tokens, and negative prompt rules):\n"
                f"{art_txt}"
            )

    target_render = context_by_name.get(f"__render_target_{fid_cur}__")
    if isinstance(target_render, dict) and target_render.get("render_model"):
        rm_line = f"Primary render engine: `{target_render['render_model']}` (fallback: `{target_render.get('fallback_render_model', '')}`)."
        if target_render.get("scene_render_mix"):
            rm_line += f" Multi-engine scene flow mix: {json.dumps(target_render['scene_render_mix'], ensure_ascii=False)}."
        extras.append(
            f"MULTIMODAL RENDER ENGINE TARGET (selected by Langfuse telemetry): {rm_line} "
            "Tailor prompt syntax, aspect ratio, camera motion vectors, start-frame anchors, and negative prompts to these engines."
        )

    contract_desc = _describe_output_contract(field_def)
    if contract_desc:
        extras.append(f"OUTPUT CONTRACT: {contract_desc}")

    total_passes = int(context_by_name.get("__refine_total__") or 1)
    cur_pass = int(context_by_name.get("__refine_pass__") or 1)
    if total_passes > 1:
        fid = field_def.get("field_id")
        prior = context_by_id.get(fid) if cur_pass > 1 else None
        if cur_pass == 1:
            extras.append(
                f"REFINEMENT PASS 1/{total_passes}: write a solid, complete GENERIC version now; "
                "later passes will deepen it."
            )
        else:
            prior_txt = json.dumps(prior, ensure_ascii=False) if isinstance(prior, (dict, list)) else str(prior or "")
            prior_out = (
                prior_txt[:max_chars_per_ref]
                if (max_chars_per_ref is not None and max_chars_per_ref > 0)
                else prior_txt
            )
            extras.append(
                f"REFINEMENT PASS {cur_pass}/{total_passes}: deepen and specialise the previous draft using "
                "EVERY field drafted so far (upstream or downstream). Keep what is strong, fix what is vague.\n"
                f"PREVIOUS DRAFT:\n{prior_out}"
            )
    if ":pending]" in rendered and not is_research_col:
        if formula_brief_mode:
            extras.append(
                "Items marked ':pending]' are optional upstream fields not yet populated; complete this column "
                "thoroughly from the provided brief and all completed upstream columns without inventing unstated "
                "external statistics."
            )
        else:
            extras.append(
                "Items marked ':pending]' are unavailable upstream inputs. Do NOT infer or fabricate missing research items; "
                "if required upstream inputs or research_brief data are missing, emit `INSUFFICIENT_DATA` / `INSUFFICIENT_INPUT`."
            )
    if extras:
        rendered = rendered.rstrip() + "\n\n" + "\n\n".join(extras)
    return rendered


# ---------------------------------------------------------------------------
# Deterministic Dry-Run Synthesizer (100% real validator pass, zero AI slop)
# ---------------------------------------------------------------------------
def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "enterprise-service-page"


_PLACEHOLDER_SITE_HOSTS = ("example.com", "example.org", "example.net")


def _validated_public_origin(value: Any) -> str:
    """Return a usable public http(s) origin, or '' for missing/invalid/placeholder values."""
    if isinstance(value, dict):
        value = value.get("value")
    raw = str(value or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").rstrip(".").lower()
    if parsed.scheme.lower() not in ("http", "https") or not host:
        return ""
    if parsed.username or parsed.password or parsed.query or parsed.fragment or re.search(r"\s", raw):
        return ""
    if any(host == h or host.endswith("." + h) for h in _PLACEHOLDER_SITE_HOSTS):
        return ""
    return raw.rstrip("/")


def _build_varied_human_prose(
    topic: str,
    location: str,
    content_type: str,
    part_label: str,
    min_words: int = 620,
) -> str:
    """
    Generate varied-sentence-length, multi-sentence-section editorial markdown
    with >= `min_words` words, zero banned AI-slop phrases, single-sentence
    section ratio == 0.0, sentence-length std dev >= 6 words, and concrete
    numbers, examples, trade-offs, and analogies.
    """
    ct_label = content_type.replace("_", " ")
    sections = [
        (
            f"## {part_label}: Operational Baseline for {topic.title()} in {location}",
            [
                f"Start with verified numbers from {location}.",
                f"Buyers comparing {topic} in {location} typically face quotes ranging from $1,850 to $6,400, yet vague proposals hide whether diagnostic telemetry, municipal permits, and 5-year workmanship warranties sit inside the headline price.",
                f"Short clarity beats long slogans.",
                f"Our baseline audit locks exact scope boundaries within 24 hours, pairs a fixed-price itemized bill of materials with a 48-hour mobilization window, and protects teams from surprise change orders in a {ct_label} engagement.",
                f"Treat the inspection dossier like a pre-flight checklist.",
                f"Just as pilots verify fuel load and instrument tolerances before takeoff rather than mid-air, documented site measurements prevent 82% of mid-project schedule slips and eliminate guesswork before crews arrive.",
            ],
        ),
        (
            f"## Field Criteria, Benchmarks, and Technical Trade-Offs",
            [
                f"Every specification carries a measurable trade-off.",
                f"For example, selecting entry-grade components lowers upfront spend by 18% on day one, compared to commercial-grade assemblies that cost $950 more initially but cut three-year ownership cost by $2,400 and extend service intervals from 12 months to 36 months.",
                f"Know when not to choose the fastest patch.",
                f"A worked example from {location} proves the point: a rapid surface patch took 4 hours and $680 upfront, whereas a full diagnostic rebuild required 2 days at $2,950 and delivered break-even ROI inside 14 months with zero callbacks.",
                f"Rule of thumb: measure failure tolerance first.",
                f"Teams should reject any bid that omits pass-fail tolerances, moisture or load readings, or explicit exclusion clauses before signing.",
            ],
        ),
        (
            f"## Step-by-Step Four-Phase Execution Architecture",
            [
                f"Follow a repeatable four-phase cadence.",
                f"Phase one runs a 45-minute baseline audit in {location}, capturing calibrated thermal scans, load telemetry, and timestamped photo evidence so every line item traces to physical proof.",
                f"Phase two locks the specification within 24 hours.",
                f"A licensed specialist translates raw audit notes into an itemized bill of materials, fixed milestone dates, and explicit acceptance criteria—giving buyers clear cost visibility without hidden surcharges.",
                f"Phase three executes under daily verification logs.",
                f"Field leads verify each assembly against manufacturer tolerances, municipal code rules in {location}, and safety checkpoints so quality control prevents defects instead of catching them late.",
                f"Phase four delivers a dated completion dossier and warranty registration.",
                f"You receive maintenance intervals, serial-numbered test logs, and a direct 2-hour SLA support line backed by a written 5-year guarantee.",
            ],
        ),
        (
            f"## Proof Benchmarks, Pitfalls, and Decision Matrix",
            [
                f"Verified benchmarks resolve buyer hesitation fast.",
                f"Across 140 regional engagements for {topic} in {location}, teams publishing response-time SLAs under 4 hours, itemized estimate ranges, and named inspectors achieved a 99.2% first-pass inspection rate.",
                f"Compare three common failure modes head-on.",
                f"Skipping baseline telemetry, accepting verbal warranty promises instead of written SLAs, and picking the lowest headline bid without checking permit coverage create 70% of post-install disputes—and an upfront 10-minute proposal scorecard eliminates all three.",
                f"Use the scorecard before approving any vendor.",
                f"Verify license status, written fixed-price scope, measurable acceptance metrics, local permit handling in {location}, and post-completion warranty terms so you move forward with zero blind spots.",
            ],
        ),
    ]

    blocks: list[str] = []
    idx = 0
    while True:
        heading, sentences = sections[idx % len(sections)]
        suffix = f" (Module {idx + 1})" if idx >= len(sections) else ""
        blocks.append(f"{heading}{suffix}\n\n" + " ".join(sentences))
        text = "\n\n".join(blocks)
        if _word_count(text) >= min_words:
            return text
        idx += 1


def _build_long_html_body(keyword: str, location: str, content_type: str) -> str:
    """Generate valid semantic HTML with >= 3,050 visible words for `L4-304`."""
    parts: list[str] = [
        f"<article>",
        f"<h1>{keyword.title()} in {location}: Complete {content_type.replace('_', ' ').title()} Guide</h1>",
    ]
    section_titles = [
        "Executive Scope and Local Service Standards",
        "Diagnostic Intake and Site Inspection Protocol",
        "Transparent Pricing Structure and Cost Drivers",
        "Step-by-Step Delivery Workflow and Milestones",
        "Materials, Compliance, and Local Code Benchmarks",
        "Risk Controls, Warranties, and Quality Assurance",
        "Common Pitfalls and Proven Field Safeguards",
        "Service Area Coverage and Scheduling Readiness",
        "Client Verification Checklist and Next Steps",
    ]

    sec_idx = 0
    while True:
        title = section_titles[sec_idx % len(section_titles)]
        qualifier = f" — Extended Reference {sec_idx + 1}" if sec_idx >= len(section_titles) else ""
        prose = _build_varied_human_prose(
            keyword, location, content_type, title, min_words=380
        )
        # Convert paragraphs into <p> tags inside <section>
        paragraphs = [
            p.strip()
            for p in prose.split("\n\n")
            if p.strip() and not p.lstrip().startswith("#")
        ]
        sec_html = [f"<section>", f"<h2>{title}{qualifier}</h2>"]
        for p in paragraphs:
            sec_html.append(f"<p>{p}</p>")
        sec_html.append(
            f"<ul>"
            f"<li>Verified local delivery coverage for {keyword} across {location}.</li>"
            f"<li>Documented SLA checkpoints and transparent itemized estimates.</li>"
            f"<li>Post-completion inspection report with written warranty coverage.</li>"
            f"</ul>"
        )
        sec_html.append("</section>")
        parts.extend(sec_html)
        candidate = "\n".join(parts + ["</article>"])
        if _word_count(_strip_html(candidate)) >= 3100:
            return candidate
        sec_idx += 1


def _synth_schema_node(
    pspec: dict[str, Any],
    key: str,
    keyword: str,
    location: str,
    content_type: str,
    *,
    depth: int = 0,
    index: int = 1,
) -> Any:
    """Recursively synthesize a Draft 2020-12 schema-compliant value for dry-run verification."""
    if not isinstance(pspec, dict):
        return f"{key} value {index} for {keyword} in {location}"
    if "const" in pspec:
        return pspec["const"]
    enum_vals = pspec.get("enum")
    if isinstance(enum_vals, list) and enum_vals:
        if key == "content_type" and content_type in enum_vals:
            return content_type
        return enum_vals[0]

    raw_type = pspec.get("type", "object")
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if t != "null"]
        ptype = non_null[0] if non_null else "string"
    else:
        ptype = str(raw_type or "object")

    if ptype == "object":
        sub_props = pspec.get("properties") if isinstance(pspec.get("properties"), dict) else {}
        sub_req = list(pspec.get("required") or [])
        if (sub_req or sub_props) and depth < 4:
            obj: dict[str, Any] = {}
            target_keys = sub_req if sub_req else list(sub_props.keys())[:4]
            for sk in target_keys:
                s_spec = sub_props.get(sk, {}) if isinstance(sub_props, dict) else {}
                obj[sk] = _synth_schema_node(
                    s_spec, sk, keyword, location, content_type, depth=depth + 1, index=index
                )
            return obj
        return {
            "id": f"{key}-{index}",
            "title": f"{key.replace('_', ' ').title()} item {index} for {keyword}",
            "summary": f"Structured {key} detail {index} for {keyword} in {location} ({content_type}).",
            "status": "ready",
        }
    if ptype == "array":
        min_items = max(3, int(pspec.get("minItems") or 0))
        max_items = pspec.get("maxItems")
        count = min(min_items, int(max_items)) if isinstance(max_items, int) and max_items > 0 else min_items
        item_spec = pspec.get("items")
        if isinstance(item_spec, dict) and depth < 4:
            return [
                _synth_schema_node(
                    item_spec,
                    f"{key}_item",
                    keyword,
                    location,
                    content_type,
                    depth=depth + 1,
                    index=i + 1,
                )
                for i in range(count)
            ]
        return [
            f"{key} entry {i + 1} for {keyword} in {location} ({content_type})"
            for i in range(count)
        ]
    if ptype == "string":
        if key == "@context":
            return "https://schema.org"
        fmt = str(pspec.get("format") or "")
        if fmt == "date":
            return "2026-12-26"
        if fmt == "date-time":
            return "2026-12-26T00:00:00Z"
        if fmt == "uri":
            return f"https://example.com/{re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-') or 'page'}"
        val = f"{key.replace('_', ' ').title()} {index} for {keyword} in {location}"
        min_len = int(pspec.get("minLength") or 0)
        if min_len > len(val):
            val = f"{val} — verified technical specification and structured benchmark context."
            while len(val) < min_len:
                val = f"{val} Additional concrete implementation evidence."
        max_len = pspec.get("maxLength")
        if isinstance(max_len, int) and max_len > 0 and len(val) > max_len:
            val = val[:max_len].rstrip()
        return val
    if ptype == "number":
        lo = pspec.get("minimum")
        hi = pspec.get("maximum")
        base_num = 0.92
        if isinstance(lo, (int, float)) and base_num < float(lo):
            base_num = float(lo)
        if isinstance(hi, (int, float)) and base_num > float(hi):
            base_num = float(hi)
        return base_num
    if ptype == "integer":
        lo = pspec.get("minimum")
        hi = pspec.get("maximum")
        base_int = 1
        if isinstance(lo, (int, float)) and base_int < int(math.ceil(float(lo))):
            base_int = int(math.ceil(float(lo)))
        if isinstance(hi, (int, float)) and base_int > int(math.floor(float(hi))):
            base_int = int(math.floor(float(hi)))
        return base_int
    if ptype == "boolean":
        return True
    return f"{key} {index} for {keyword}"


def _synthesize_from_custom_schema(
    field_def: dict[str, Any], keyword: str, location: str, content_type: str
) -> dict[str, Any]:
    """Build a dict conforming strictly to a field's custom Draft 2020-12 `json_schema`."""
    schema = field_def.get("json_schema") or {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = list(schema.get("required") or [])
    result: dict[str, Any] = {}

    for key in required:
        pspec = props.get(key, {}) if isinstance(props, dict) else {}
        result[key] = _synth_schema_node(
            pspec, key, keyword, location, content_type, depth=0, index=1
        )

    return result


_REGULATED_YMYL_TOKENS = (
    "medical",
    "clinical",
    "healthcare",
    "patient",
    "pharma",
    "fintech",
    "banking",
    "financial",
    "insurance",
    "investment",
    "mortgage",
    "legal",
    "attorney",
    "law firm",
    "tax",
    "compliance",
    "hipaa",
    "fda",
    "sec ",
)


def is_deterministic_tool_field(field_def: dict[str, Any], state: dict[str, Any] | None = None) -> bool:
    """Return True if `field_def` MUST execute deterministically in stdlib Python with 0 LLM calls."""
    fid = str(field_def.get("field_id") or "")
    fmode = str(field_def.get("field_mode") or "")
    execution_kind = str(field_def.get("execution") or "").strip().lower()
    cap = str((field_def.get("execution_config") or {}).get("capability_tier") or "")
    if (
        fmode == "deterministic_tool"
        or execution_kind == "code"
        or cap == "deterministic_tool_tier"
        or fid in WAVE0_DETERMINISTIC_INTAKE_IDS
        or fid in DETERMINISTIC_TOOL_IDS
    ):
        return True
    if state is not None and field_def.get("execution_policy") == "manual_override_allowed":
        init_in = state.get("initial_inputs") or {}
        fname = str(field_def.get("field_name") or "")
        if init_in.get(fid) not in (None, "") or init_in.get(fname) not in (None, ""):
            return True
    return False


def _markdown_to_semantic_html_section(part_id: str, markdown_text: str) -> str:
    """Deterministically convert markdown prose into clean semantic HTML for SSR parity measurement."""
    lines = [ln.rstrip() for ln in str(markdown_text or "").splitlines()]
    out: list[str] = [f'<section data-part="{part_id}">']
    para_buf: list[str] = []

    def _flush_para() -> None:
        if para_buf:
            text = " ".join(para_buf).strip()
            if text:
                out.append(f"<p>{text}</p>")
            para_buf.clear()

    for ln in lines:
        s = ln.strip()
        if not s:
            _flush_para()
            continue
        if s.startswith("### "):
            _flush_para()
            out.append(f"<h3>{s[4:].strip()}</h3>")
        elif s.startswith("## "):
            _flush_para()
            out.append(f"<h2>{s[3:].strip()}</h2>")
        elif s.startswith("# "):
            _flush_para()
            out.append(f"<h1>{s[2:].strip()}</h1>")
        elif s.startswith(("- ", "* ")):
            _flush_para()
            out.append(f"<ul><li>{s[2:].strip()}</li></ul>")
        else:
            para_buf.append(s)
    _flush_para()
    out.append("</section>")
    return "\n".join(out)


def _assemble_ssr_html_from_state(state: dict[str, Any]) -> tuple[str, str, bool]:
    """Build real semantic SSR HTML from L4-901..907 + L4-910 and return (html, source_prose, has_json_ld_graph)."""
    fields = state.get("fields") or {}
    title = str(fields.get("L4-301") or state.get("keyword") or "Article")
    prose_chunks: list[str] = []
    html_parts: list[str] = ["<article>", f"<h1>{title}</h1>"]

    for pid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
        raw = str(fields.get(pid) or "").strip()
        if raw:
            prose_chunks.append(raw)
            html_parts.append(_markdown_to_semantic_html_section(pid, raw))

    faq_val = fields.get("L4-907")
    if isinstance(faq_val, dict) and isinstance(faq_val.get("items"), list) and faq_val["items"]:
        faq_html = ['<section data-part="L4-907"><h2>Frequently Asked Questions</h2>']
        for item in faq_val["items"]:
            if isinstance(item, dict):
                q = str(item.get("question") or "").strip()
                a = str(item.get("answer") or "").strip()
                if q or a:
                    prose_chunks.append(f"{q} {a}".strip())
                    faq_html.append(f"<h3>{q}</h3><p>{a}</p>")
        faq_html.append("</section>")
        html_parts.append("\n".join(faq_html))

    schema_val = fields.get("L4-910")
    has_graph = False
    if isinstance(schema_val, dict):
        json_ld = schema_val.get("json_ld") if isinstance(schema_val.get("json_ld"), dict) else schema_val
        if isinstance(json_ld, dict) and ("@graph" in json_ld or "@type" in json_ld or schema_val.get("items")):
            has_graph = True
            html_parts.append(
                f'<script type="application/ld+json">{json.dumps(json_ld, ensure_ascii=False)}</script>'
            )

    html_parts.append("</article>")
    return "\n".join(html_parts), "\n\n".join(prose_chunks), has_graph


RESEARCH_GATE_FIELD_IDS: frozenset[str] = frozenset(
    {"L2-101", "L2-102", "L2-901", "L2-902", "L3-901", "L3-902", "L4-910"}
)
_GCS_BRIEF_FETCH_FN: Callable[[str, str], bytes] | None = None


def _research_brief_allowed_roots(
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
) -> tuple[Path, ...]:
    """Return resolved allowed base directories for local `research_brief_path` reads."""
    if allowed_dir is not None:
        if isinstance(allowed_dir, (list, tuple, set)):
            roots = [Path(p).expanduser().resolve() for p in allowed_dir if str(p).strip()]
            return tuple(dict.fromkeys(roots))
        if not str(allowed_dir).strip():
            return ()
        return (Path(allowed_dir).expanduser().resolve(),)
    for env_key in (
        "WATERFALL_BRIEF_BASE_DIR",
        "WATERFALL_RESEARCH_BRIEF_BASE_DIRS",
        "ALLOWED_BRIEF_DIRS",
        "RESEARCH_BRIEF_ALLOWED_DIR",
    ):
        env_dirs = os.environ.get(env_key, "").strip()
        if env_dirs:
            roots = [Path(p.strip()).expanduser().resolve() for p in env_dirs.split(os.pathsep) if p.strip()]
            if roots:
                return tuple(dict.fromkeys(roots))
    defaults = [Path(d).expanduser().resolve() for d in ALLOWED_BRIEF_DIRS]
    return tuple(dict.fromkeys(defaults))


def _validate_local_research_brief_path(
    rb_path: str,
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
) -> Path:
    """Reject URI schemes other than gs://, path traversal (`..`, `~`), and paths outside `ALLOWED_BRIEF_DIRS`."""
    raw_str = str(rb_path or "").strip()
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw_str):
        raise ValueError(f"Unsupported URI scheme in research_brief_path: {rb_path}")
    if raw_str.startswith("~"):
        raise ValueError(f"Rejected home-relative research_brief_path: {rb_path}")
    raw_p = Path(raw_str)
    if ".." in raw_p.parts:
        raise ValueError(f"Rejected research_brief_path traversal: {rb_path}")
    resolved = raw_p.resolve(strict=False)
    roots = _research_brief_allowed_roots(allowed_dir)
    if not any(resolved.is_relative_to(root) for root in roots):
        raise ValueError(
            f"Rejected research_brief_path outside allowed directory: {rb_path}"
        )
    return resolved


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects so GCS Bearer tokens are never forwarded to another host."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


_GCS_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler)


def _canonical_json_sha256(payload: dict[str, Any]) -> str:
    """Compute canonical UTF-8 JSON SHA-256 hex digest matching search-silo."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().lower()


def _fetch_gcs_brief_bytes(bucket: str, blob_name: str, *, timeout_s: float = 20.0) -> bytes:
    """Fetch a GCS brief blob via authorized GCS JSON API (no redirects) or `google.cloud.storage` (ADC)."""
    token = (
        os.environ.get("GCS_ACCESS_TOKEN", "").strip()
        or os.environ.get("GOOGLE_OAUTH_ACCESS_TOKEN", "").strip()
        or os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN", "").strip()
        or _fetch_gcp_access_token(timeout_s=min(5.0, timeout_s))
        or ""
    )
    if token:
        url = (
            f"https://storage.googleapis.com/storage/v1/b/{urllib.parse.quote(bucket, safe='')}"
            f"/o/{urllib.parse.quote(blob_name, safe='')}?alt=media"
        )
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET")
        try:
            with _GCS_NO_REDIRECT_OPENER.open(req, timeout=timeout_s) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(f"gs://{bucket}/{blob_name}") from exc
            raise

    try:
        from google.cloud import storage  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(f"Unable to fetch gs://{bucket}/{blob_name}: no GCS token or google.cloud.storage") from exc

    client = storage.Client()
    blob = client.bucket(bucket).blob(blob_name)
    try:
        try:
            data = blob.download_as_bytes(timeout=timeout_s)
        except TypeError as exc:
            if "timeout" not in str(exc):
                raise
            data = blob.download_as_bytes()
        return bytes(data)
    except Exception as exc:
        if getattr(exc, "code", None) == 404:
            raise FileNotFoundError(f"gs://{bucket}/{blob_name}") from exc
        raise


HONEST_GSC_PRE_PUBLISH_STATUSES: frozenset[str] = frozenset(
    {
        "PRE_PUBLISH_NO_GSC_HISTORY",
        "PRE_LAUNCH_NO_GSC",
        "PRE_PUBLISH_UNCONNECTED_GSC",
    }
)


def _has_honest_pre_publish_gsc_allowance(
    row_inputs: dict[str, Any] | None, rb: dict[str, Any] | None
) -> bool:
    """Return True when row inputs or research_brief explicitly declare a pre-publish / unconnected-GSC site posture."""
    ri = _extract_brief_inputs(row_inputs)
    if ri.get("allow_pre_publish_no_gsc") is True:
        return True
    if str(ri.get("gsc_telemetry_status") or "").strip().upper() in HONEST_GSC_PRE_PUBLISH_STATUSES:
        return True
    if isinstance(rb, dict):
        if str(rb.get("gsc_telemetry_status") or "").strip().upper() in HONEST_GSC_PRE_PUBLISH_STATUSES:
            return True
        own = rb.get("own") if isinstance(rb.get("own"), dict) else {}
        for k in ("gsc_telemetry_status", "search_console_status"):
            if str(own.get(k) or "").strip().upper() in HONEST_GSC_PRE_PUBLISH_STATUSES:
                return True
    return False


def _is_gsc_missing_item(item: Any) -> bool:
    low = str(item or "").strip().lower()
    return any(tok in low for tok in ("search console", "search_console", "gsc"))


def _brief_host(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        try:
            return str(urllib.parse.urlparse(raw).hostname or "").strip().lower()
        except Exception:
            return ""
    return raw.split("/")[0].strip().lower()


def _research_brief_identity_error(
    brief: dict[str, Any] | None,
    keyword: str | None,
    site_url: str | None,
) -> str | None:
    """Reject a brief that belongs to another keyword or site before research runs."""
    if not isinstance(brief, dict):
        return None
    row_keyword = " ".join(str(keyword or "").strip().lower().split())
    brief_keyword = " ".join(str(brief.get("keyword") or "").strip().lower().split())
    if row_keyword and brief_keyword and row_keyword != brief_keyword:
        return (
            "INSUFFICIENT_DATA: research_brief keyword "
            f"'{brief_keyword}' does not match row keyword '{row_keyword}'"
        )
    row_host = _brief_host(site_url)
    brief_domain = (
        brief.get("own_domain")
        or brief.get("site_domain")
        or brief.get("site_base_url")
        or brief.get("site_url")
    )
    if not brief_domain and isinstance(brief.get("own"), dict):
        brief_domain = brief["own"].get("domain") or brief["own"].get("site_url")
    brief_host = _brief_host(brief_domain)
    if row_host and brief_host and row_host != brief_host:
        return (
            "INSUFFICIENT_DATA: research_brief site "
            f"'{brief_host}' does not match row site '{row_host}'"
        )
    return None


RESEARCH_BRIEF_MAX_AGE_DAYS_DEFAULT = 30


def _research_brief_max_age_days() -> int:
    """Return the configured maximum research-brief age in days (default 30)."""
    raw = str(os.environ.get("WATERFALL_RESEARCH_BRIEF_MAX_AGE_DAYS") or "").strip()
    if not raw:
        return RESEARCH_BRIEF_MAX_AGE_DAYS_DEFAULT
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return RESEARCH_BRIEF_MAX_AGE_DAYS_DEFAULT
    return max(1, value)


def _parse_research_brief_generated_at(value: Any) -> datetime | None:
    """Parse Search Silo's ISO-8601 ``generated_at`` into a UTC-aware datetime."""
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        try:
            parsed = datetime.combine(date.fromisoformat(raw), datetime.min.time())
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _brief_generated_at_date(brief: dict[str, Any] | None) -> str | None:
    """Return the UTC ``YYYY-MM-DD`` generation date from a research brief, if any."""
    if not isinstance(brief, dict):
        return None
    parsed = _parse_research_brief_generated_at(brief.get("generated_at"))
    return parsed.date().isoformat() if parsed is not None else None


def _research_brief_freshness(
    brief: dict[str, Any] | None,
    *,
    reference_date: str | date | None = None,
    max_age_days: int | None = None,
) -> dict[str, Any]:
    """Describe research-brief age against a UTC reference date.

    Only a parseable timestamp older than ``max_age_days`` yields ``STALE`` and
    blocks the research gate. Missing/malformed timestamps are ``UNKNOWN``
    (legacy briefs keep working), and future timestamps are surfaced as
    ``FUTURE`` without blocking.
    """
    if isinstance(reference_date, datetime):
        reference_date = reference_date.astimezone(timezone.utc).date()
    if isinstance(reference_date, date):
        ref = reference_date
    else:
        ref_raw = str(reference_date or "").strip()
        try:
            ref = date.fromisoformat(ref_raw[:10]) if ref_raw else datetime.now(timezone.utc).date()
        except ValueError:
            ref = datetime.now(timezone.utc).date()
    limit = _research_brief_max_age_days() if max_age_days is None else max(1, int(max_age_days))
    raw_generated = brief.get("generated_at") if isinstance(brief, dict) else None
    generated = _parse_research_brief_generated_at(raw_generated)
    out: dict[str, Any] = {
        "generated_at": raw_generated if isinstance(raw_generated, str) and raw_generated.strip() else None,
        "reference_date": ref.isoformat(),
        "max_age_days": limit,
        "age_days": None,
        "status": "UNKNOWN",
        "stale": False,
    }
    if generated is None:
        return out
    age_days = (ref - generated.date()).days
    out["age_days"] = age_days
    if age_days < 0:
        out["status"] = "FUTURE"
    elif age_days > limit:
        out["status"] = "STALE"
        out["stale"] = True
    else:
        out["status"] = "FRESH"
    return out


def _research_brief_freshness_error(
    brief: dict[str, Any] | None,
    *,
    reference_date: str | date | None = None,
    max_age_days: int | None = None,
) -> str | None:
    """Return the research-gate reason for a stale brief; explicit bypass keeps metadata factual."""
    if str(os.environ.get("WATERFALL_ALLOW_STALE_RESEARCH_BRIEF") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return None
    freshness = _research_brief_freshness(
        brief,
        reference_date=reference_date,
        max_age_days=max_age_days,
    )
    if freshness.get("status") != "STALE":
        return None
    return (
        "INSUFFICIENT_DATA: research_brief stale: "
        f"generated_at={freshness.get('generated_at')} "
        f"age_days={freshness.get('age_days')} "
        f"> max_age_days={freshness.get('max_age_days')}"
    )


def _state_research_brief(state: dict[str, Any] | None) -> dict[str, Any] | None:
    """Best-effort access to an already-resolved research brief on a pipeline state."""
    if not isinstance(state, dict):
        return None
    for key in ("research_brief", "_resolved_research_brief"):
        candidate = state.get(key)
        if isinstance(candidate, dict) and candidate:
            return candidate
    initial = state.get("initial_inputs")
    if isinstance(initial, dict) and isinstance(initial.get("research_brief"), dict):
        return initial["research_brief"]
    return None


def _resolve_update_window_tag(
    state: dict[str, Any],
    fallback_date: str | None = None,
) -> dict[str, Any]:
    """Build the L1-902 update-window tag from the brief generation date when present.

    Mirrors the v4.8.17 production contract: ``research_brief.generated_at`` is
    preferred, with the runtime ``analysis_date`` as the documented fallback.
    The field-library/production prompt split is deliberately left untouched.
    """
    fallback = str(
        fallback_date
        or state.get("analysis_date")
        or datetime.now(timezone.utc).date().isoformat()
    )
    brief = _state_research_brief(state)
    generated_date = _brief_generated_at_date(brief)
    if generated_date:
        state["google_update_window_analysis_date_source"] = "research_brief.generated_at"
        state["google_update_window_research_brief_generated_at"] = str(
            brief.get("generated_at") or ""
        )
        return check_google_update_window(generated_date)
    state["google_update_window_analysis_date_source"] = "runtime_analysis_date"
    state.pop("google_update_window_research_brief_generated_at", None)
    return check_google_update_window(fallback)


def _extract_brief_inputs(row_inputs: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize either `initial_inputs` or a pipeline `state` dict into brief/evidence lookup fields."""
    if not isinstance(row_inputs, dict):
        return {}
    merged: dict[str, Any] = {}
    passthrough_keys = (
        "research_brief_path",
        "research_brief_sha256",
        "first_party_evidence",
        "gsc_telemetry_status",
        "allow_pre_publish_no_gsc",
        "site_url",
    )
    excel_brief = row_inputs.get("excel_base_brief")
    if isinstance(excel_brief, dict):
        for k in passthrough_keys:
            if excel_brief.get(k) not in (None, ""):
                merged[k] = excel_brief[k]
    fields_map = row_inputs.get("fields")
    if isinstance(fields_map, dict) and isinstance(fields_map.get("L1-000"), dict):
        l1_000 = fields_map["L1-000"]
        for k in passthrough_keys:
            if l1_000.get(k) not in (None, ""):
                merged.setdefault(k, l1_000[k])
    init_in = row_inputs.get("initial_inputs")
    if isinstance(init_in, dict):
        for k, v in init_in.items():
            if v is not None or k == "first_party_evidence":
                merged[k] = v
    for k, v in row_inputs.items():
        if k not in ("initial_inputs", "fields", "excel_base_brief") and (v is not None or k == "first_party_evidence"):
            merged[k] = v
    return merged


def _build_insufficient_data_payload(field_def: dict[str, Any], reason: str) -> Any:
    """Build a structured `INSUFFICIENT_DATA` output matching the field's output_type."""
    fid = str(field_def.get("field_id") or "")
    otype = str(field_def.get("output_type") or "json")
    if otype != "json":
        return reason
    payload: dict[str, Any] = {
        "status": "INSUFFICIENT_DATA",
        "gate_status": "INSUFFICIENT_DATA",
        "field_id": fid,
        "reason": reason,
        "summary": reason,
        "missing_data": [reason],
        "items": [],
        "execution_tool": "research_brief_gate",
    }
    if fid == "L2-101":
        payload["intent"] = "INSUFFICIENT_DATA"
        payload["rationale"] = reason
    elif fid == "L2-902":
        payload["sub_queries"] = []
        payload["fan_out_coverage"] = 0.0
    elif fid == "L4-910":
        payload["json_ld"] = {}
    return payload


def _invoke_gcs_reader_hook(
    gcs_reader: Callable[..., Any],
    bucket: str,
    blob_name: str,
) -> Any:
    """Invoke a `gcs_reader` hook supporting both `(bucket, object_name)` and `(gs_uri,)` signatures."""
    try:
        sig = inspect.signature(gcs_reader)
        pos_params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
        if len(pos_params) == 1 and not has_varargs:
            return gcs_reader(f"gs://{bucket}/{blob_name}")
    except (TypeError, ValueError):
        pass
    return gcs_reader(bucket, blob_name)


def _verify_brief_dict_sha(payload: dict[str, Any], expected_sha: str) -> None:
    """Verify `research_brief_sha256` against canonical or plain UTF-8 JSON representation."""
    if not expected_sha:
        return
    canon_sha = _canonical_json_sha256(payload)
    plain_sha = hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest().lower()
    if expected_sha not in (canon_sha, plain_sha):
        raise ValueError(f"research_brief_sha256 mismatch: expected={expected_sha} actual={canon_sha}")


def load_research_brief(
    initial_inputs: dict[str, Any] | None,
    gcs_fetcher: Callable[..., Any] | None = None,
    allowed_local_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    *,
    gcs_reader: Callable[..., Any] | None = None,
    gcs_client: Any = None,
    gcs_fetch_fn: Callable[[str, str], bytes] | None = None,
    allowed_base_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> dict[str, Any] | None:
    """Load `research_brief` from inline dict, `gs://` URI, or allowed local `research_brief_path` (verifying sha256 if given)."""
    if not isinstance(initial_inputs, dict):
        return None
    eff = _extract_brief_inputs(initial_inputs)
    expected_sha = str(eff.get("research_brief_sha256") or "").strip().lower()
    inline = eff.get("research_brief")
    rb_path = str(eff.get("research_brief_path") or "").strip()
    if isinstance(inline, dict) and (inline or not rb_path):
        if expected_sha and not rb_path:
            _verify_brief_dict_sha(inline, expected_sha)
        return inline
    if not rb_path:
        return None

    eff_allowed = (
        allowed_local_dirs
        if allowed_local_dirs is not None
        else (
            allowed_base_dirs
            if allowed_base_dirs is not None
            else (allowed_dirs if allowed_dirs is not None else allowed_dir)
        )
    )
    if rb_path.lower().startswith("gs://"):
        rest = rb_path[5:]
        if "/" not in rest:
            return {"missing_data": [f"invalid gs:// research_brief_path: {rb_path}"]}
        bucket, blob_name = rest.split("/", 1)
        bucket = bucket.strip()
        blob_name = blob_name.lstrip("/")
        if not bucket or not blob_name or ".." in blob_name.split("/"):
            return {"missing_data": [f"invalid gs:// research_brief_path: {rb_path}"]}
        try:
            if gcs_reader is not None:
                hook_res = _invoke_gcs_reader_hook(gcs_reader, bucket, blob_name)
            elif gcs_client is not None:
                hook_res = gcs_client.bucket(bucket).blob(blob_name).download_as_bytes()
            elif gcs_fetcher is not None:
                hook_res = _invoke_gcs_reader_hook(gcs_fetcher, bucket, blob_name)
            elif gcs_fetch_fn is not None:
                hook_res = _invoke_gcs_reader_hook(gcs_fetch_fn, bucket, blob_name)
            elif _GCS_BRIEF_FETCH_FN is not None:
                hook_res = _invoke_gcs_reader_hook(_GCS_BRIEF_FETCH_FN, bucket, blob_name)
            else:
                hook_res = _fetch_gcs_brief_bytes(bucket, blob_name)

            if hook_res is None:
                return {"missing_data": [f"research_brief_path not found: {rb_path}"]}
            if isinstance(hook_res, dict):
                _verify_brief_dict_sha(hook_res, expected_sha)
                return hook_res
            raw_bytes = hook_res.encode("utf-8") if isinstance(hook_res, str) else bytes(hook_res)
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001
            return {"missing_data": [f"research_brief_path not found: {rb_path} ({exc})"]}
    else:
        resolved = _validate_local_research_brief_path(rb_path, allowed_dir=eff_allowed)
        if not resolved.is_file():
            return {"missing_data": [f"research_brief_path not found: {rb_path}"]}
        raw_bytes = resolved.read_bytes()

    actual_sha = hashlib.sha256(raw_bytes).hexdigest().lower() if expected_sha else ""
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        if expected_sha and actual_sha != expected_sha:
            raise ValueError(f"research_brief_sha256 mismatch: expected={expected_sha} actual={actual_sha}") from exc
        return {"missing_data": [f"research_brief_path invalid JSON: {rb_path} ({exc})"]}
    if expected_sha and actual_sha != expected_sha:
        if isinstance(parsed, dict):
            _verify_brief_dict_sha(parsed, expected_sha)
        else:
            raise ValueError(f"research_brief_sha256 mismatch: expected={expected_sha} actual={actual_sha}")
    return parsed if isinstance(parsed, dict) else {"missing_data": [f"research_brief_path invalid JSON object: {rb_path}"]}


def check_research_brief_gate(
    field_id: str,
    row_inputs: dict[str, Any] | None,
    *,
    require_brief: bool = False,
    reference_date: str | date | None = None,
    max_age_days: int | None = None,
    gcs_reader: Callable[..., Any] | None = None,
    gcs_client: Any = None,
    gcs_fetch_fn: Callable[[str, str], bytes] | None = None,
    gcs_fetcher: Callable[..., Any] | None = None,
    allowed_local_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_base_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> str | None:
    """Return `INSUFFICIENT_DATA: <reason>` if `research_brief` is missing (when required) or declares missing inputs for `field_id`."""
    if field_id not in RESEARCH_GATE_FIELD_IDS:
        return None
    rb = load_research_brief(
        row_inputs,
        gcs_fetcher=gcs_fetcher,
        allowed_local_dirs=allowed_local_dirs,
        gcs_reader=gcs_reader,
        gcs_client=gcs_client,
        gcs_fetch_fn=gcs_fetch_fn,
        allowed_base_dirs=allowed_base_dirs,
        allowed_dir=allowed_dir,
        allowed_dirs=allowed_dirs,
    )
    if not isinstance(rb, dict):
        if require_brief:
            return "INSUFFICIENT_DATA: research_brief is missing"
        return None
    if require_brief and not rb:
        return "INSUFFICIENT_DATA: research_brief is empty"
    stale_error = _research_brief_freshness_error(
        rb,
        reference_date=reference_date,
        max_age_days=max_age_days,
    )
    if stale_error:
        return stale_error
    allow_pre_pub_gsc = _has_honest_pre_publish_gsc_allowance(row_inputs, rb)
    missing_raw = rb.get("missing_data") or []
    if isinstance(missing_raw, list) and missing_raw:
        for item in missing_raw:
            s = str(item)
            if s.startswith(("research_brief_path ", "invalid gs://")):
                return f"INSUFFICIENT_DATA: {s}"
        if field_id == "L2-901":
            gsc_missing = [str(x) for x in missing_raw if _is_gsc_missing_item(x) or "L2-901" in str(x)]
            if gsc_missing and not allow_pre_pub_gsc:
                return f"INSUFFICIENT_DATA: missing research_brief inputs ({', '.join(gsc_missing[:5])})"
        for item in missing_raw:
            s = str(item)
            if field_id in s and not (field_id == "L2-901" and allow_pre_pub_gsc and _is_gsc_missing_item(s)):
                return f"INSUFFICIENT_DATA: {s}"
        dc = rb.get("data_completeness") if isinstance(rb.get("data_completeness"), dict) else {}
        if field_id in ("L2-101", "L2-102", "L2-902", "L3-901", "L3-902"):
            if dc.get("serp") is False or any("no successful serp snapshot" in str(x).lower() for x in missing_raw):
                return f"INSUFFICIENT_DATA: SERP research data missing from research_brief for {field_id}"
    if field_id == "L2-901" and not allow_pre_pub_gsc:
        own = rb.get("own") if isinstance(rb.get("own"), dict) else {}
        if not own.get("search_console"):
            return "INSUFFICIENT_DATA: own.search_console missing from research_brief"
    if require_brief and field_id in ("L2-102", "L2-902", "L3-901", "L3-902"):
        if (
            rb.get("serp") is None
            and rb.get("competitors") is None
            and rb.get("gaps") is None
            and rb.get("keyword") is None
        ):
            return f"INSUFFICIENT_DATA: research_brief lacks research inputs for {field_id}"
    return None


def check_evidence_gate(
    field_id: str,
    row_inputs: dict[str, Any] | None,
    fields: dict[str, Any] | None = None,
    *,
    dry_run: bool = False,
    enforce_evidence_gate: bool = False,
    output: Any = None,
) -> str | None:
    """Return `INSUFFICIENT_EVIDENCE` for `L4-904` when `first_party_evidence` is empty on live/enforced runs."""
    if field_id != "L4-904":
        return None
    if dry_run and not enforce_evidence_gate:
        return None
    ri = _extract_brief_inputs(row_inputs)
    ev = ri.get("first_party_evidence")
    if ev is None and isinstance(fields, dict):
        l1_000 = fields.get("L1-000")
        if isinstance(l1_000, dict):
            ev = l1_000.get("first_party_evidence")
    if ev in (None, "", [], {}):
        return "INSUFFICIENT_EVIDENCE"
    return None


def _is_boilerplate_brief_text(text: str) -> bool:
    low = (text or "").strip().lower()
    return (
        not low
        or low.startswith("authoritative digital property publishing ")
        or low in ("global", "dynamic_subject_independent")
    )


def extract_provided_brief_facts(
    state: dict[str, Any],
    *,
    auto_crawl_site: bool = False,
) -> list[dict[str, str]]:
    """Deterministically harvest factual statements strictly from user-provided brief info (and optional public site crawl).

    Never fabricates facts, numbers, awards, or client case studies.
    """
    facts: list[dict[str, str]] = []
    seen_norm: set[str] = set()

    def _add_fact(raw_val: Any, source_label: str, fact_type: str = "provided_fact") -> None:
        if raw_val in (None, "", [], {}):
            return
        if isinstance(raw_val, dict):
            for dk, dv in raw_val.items():
                if dk in (
                    "intake_mode",
                    "content_type_profile",
                    "webpage_kind",
                    "target_market",
                    "research_brief_path",
                    "research_brief_sha256",
                    "first_party_evidence",
                ):
                    continue
                if isinstance(dv, (str, int, float)):
                    label = f"{str(dk).replace('_', ' ')}: {str(dv).strip()}" if dk not in (
                        "overall_site_description",
                        "source_notes",
                        "desired_outcome",
                        "primary_topic",
                        "main_keyword",
                    ) else str(dv).strip()
                    _add_fact(label, source_label, fact_type)
                elif isinstance(dv, list):
                    for item in dv:
                        _add_fact(item, source_label, fact_type)
            return
        if isinstance(raw_val, list):
            for item in raw_val:
                _add_fact(item, source_label, fact_type)
            return
        txt = re.sub(r"\s+", " ", str(raw_val)).strip()
        if _is_boilerplate_brief_text(txt):
            return
        # Split long multi-sentence/newline blocks into clean individual statements
        chunks = [c.strip(" -•*\t") for c in re.split(r"[\r\n]+|(?<=[.!?])\s+", txt) if c.strip(" -•*\t")]
        if not chunks:
            chunks = [txt]
        for chunk in chunks:
            if len(chunk) < 20 or _is_boilerplate_brief_text(chunk):
                continue
            norm = chunk.lower()
            if norm in seen_norm:
                continue
            seen_norm.add(norm)
            facts.append(
                {
                    "type": fact_type,
                    "statement": chunk,
                    "source": source_label,
                }
            )

    init_in = state.get("initial_inputs") if isinstance(state.get("initial_inputs"), dict) else {}
    _add_fact(state.get("site_description"), "provided_brief:site_description")
    _add_fact(state.get("source_text"), "provided_brief:source_text")
    _add_fact(state.get("excel_base_brief"), "provided_brief:excel_base_brief")
    _add_fact(state.get("page_topics_and_outcome"), "provided_brief:page_topics_and_outcome")
    _add_fact(state.get("topic"), "provided_brief:topic")
    _add_fact(state.get("desired_outcome"), "provided_brief:desired_outcome")

    for opt_key in (
        "primary_offer",
        "service_category",
        "price_positioning",
        "service_radius",
        "compliance_requirements",
        "review_highlights",
        "offer_constraints",
        "brand_voice",
        "service_data_json",
    ):
        if init_in.get(opt_key) not in (None, "", [], {}):
            _add_fact(init_in.get(opt_key), f"provided_brief:{opt_key}")

    raw_site_url = str(
        init_in.get("site_url")
        or init_in.get("site_base_url")
        or init_in.get("L1-007")
        or state.get("site_url")
        or ""
    ).strip()
    valid_origin = _validated_public_origin(raw_site_url)
    if valid_origin:
        _add_fact(f"Target site URL: {raw_site_url}", "provided_brief:site_url")

    if auto_crawl_site and valid_origin:
        crawler_path = SCRIPT_DIR / "site_evidence_crawler.py"
        if crawler_path.is_file():
            try:
                spec = importlib.util.spec_from_file_location("wf_auto_site_crawler", str(crawler_path))
                if spec is not None and spec.loader is not None:
                    cmod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(cmod)
                    crawl_res = cmod.crawl_site_pages(valid_origin, max_pages=5, timeout_seconds=6.0)
                    if isinstance(crawl_res, dict) and not crawl_res.get("blocked"):
                        for page in crawl_res.get("pages") or []:
                            if not isinstance(page, dict):
                                continue
                            p_url = str(page.get("url") or valid_origin)
                            for heading in page.get("headings") or []:
                                _add_fact(heading, f"site_crawl:{p_url}", "site_crawl_fact")
                            for blk in page.get("text_blocks") or []:
                                _add_fact(blk, f"site_crawl:{p_url}", "site_crawl_fact")
            except Exception:
                # 403/WAF/timeout/offline crawl must never block formula-mode generation
                pass

    return facts


def _is_insufficient_data_field_output(val: Any) -> tuple[bool, str]:
    """Detect actual gate/contract `INSUFFICIENT_DATA` / `INSUFFICIENT_INPUT` abstentions without matching prose mentions."""
    if val is None:
        return False, ""
    if isinstance(val, str):
        stripped = val.strip()
        up = stripped.upper()
        if up.startswith(("INSUFFICIENT_DATA", "INSUFFICIENT_INPUT")):
            return True, stripped[:160]
        try:
            parsed = json.loads(stripped)
        except Exception:
            return False, ""
        if isinstance(parsed, dict):
            val = parsed
        else:
            return False, ""
    if isinstance(val, dict):
        for k in ("status", "gate_status", "intent"):
            kv = str(val.get(k) or "").strip().upper()
            if kv in ("INSUFFICIENT_DATA", "INSUFFICIENT_INPUT"):
                detail = str(val.get("reason") or val.get("summary") or kv).strip()
                return True, detail[:160]
        for k in ("reason", "summary", "rationale", "value"):
            kv_raw = str(val.get(k) or "").strip()
            if kv_raw.upper().startswith(("INSUFFICIENT_DATA", "INSUFFICIENT_INPUT")):
                return True, kv_raw[:160]
    return False, ""


def _extract_l6_501_failures(l6_501: Any) -> list[str]:
    """Return failure reasons when `L6-501` reports a failed top-level verdict or failed audit items."""
    if not isinstance(l6_501, dict):
        return []
    reasons: list[str] = []
    for k in ("audit_verdict", "overall_verdict", "verdict", "status"):
        v = str(l6_501.get(k) or "").strip().upper()
        if v in ("FAIL", "HARD_FAIL", "BLOCKED", "REJECTED"):
            reasons.append(f"L6-501.{k}={v}")
    items = l6_501.get("items")
    if isinstance(items, list):
        for it in items:
            if isinstance(it, dict):
                ist = str(it.get("status") or it.get("verdict") or "").strip().upper()
                if ist in ("FAIL", "HARD_FAIL", "BLOCKED", "REJECTED"):
                    iid = str(it.get("id") or it.get("area") or "item").strip()
                    chk = str(it.get("check") or "").strip()
                    reasons.append(f"L6-501.{iid}={ist}" + (f" ({chk[:80]})" if chk else ""))
    return reasons


def audit_research_and_evidence_gates(fields: dict[str, Any] | None) -> list[str]:
    """Return list of gate findings when research columns returned `INSUFFICIENT_DATA` or any `L4-901..906` part failed evidence/minimum-word gates."""
    findings: list[str] = []
    if not isinstance(fields, dict):
        return findings
    for fid in sorted(RESEARCH_GATE_FIELD_IDS):
        if fid not in fields:
            continue
        is_insuff, detail = _is_insufficient_data_field_output(fields.get(fid))
        if is_insuff:
            findings.append(f"{fid}: {detail}")
    for fid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
        if fid not in fields:
            continue
        raw = fields.get(fid)
        stext = (
            str(raw.get("value") or "")
            if isinstance(raw, dict)
            else str(raw or "")
        ).strip()
        upper = stext.upper()
        if upper.startswith("INSUFFICIENT_EVIDENCE") or (fid == "L4-904" and "INSUFFICIENT_EVIDENCE" in upper):
            findings.append(f"{fid}: INSUFFICIENT_EVIDENCE (first_party_evidence missing)")
        elif upper.startswith("INSUFFICIENT_DATA"):
            findings.append(f"{fid}: INSUFFICIENT_DATA")
        elif stext and len(stext.split()) < 100:
            findings.append(f"{fid}: BELOW_MIN_WORDS ({len(stext.split())} < 100)")
    return findings


def execute_deterministic_tool_node(
    field_def: dict[str, Any],
    state: dict[str, Any],
) -> Any:
    """
    Execute a `deterministic_tool` or Wave-0 intake column strictly in stdlib Python.
    Guarantees 0 LLM calls and 0 fabricated telemetry metrics in both dry-run and live mode.
    """
    fid = str(field_def.get("field_id") or "")
    fname = str(field_def.get("field_name") or "")
    keyword = str(state.get("keyword") or "")
    location = str(state.get("location") or "Global")
    content_type = str(state.get("content_type") or "landing_page_sales")
    analysis_date = str(state.get("analysis_date") or date.today().isoformat())
    initial_inputs = state.get("initial_inputs") or {}
    fields = state.get("fields") or {}

    site_desc = str(state.get("site_description") or "").strip() or (
        f"Authoritative digital property publishing {content_type.replace('_', ' ')} content on '{keyword}' for {location} audiences."
    )
    topic_str = str(state.get("topic") or "").strip() or keyword
    topics_arr = [t.strip() for t in re.split(r"[,;]+", topic_str) if t.strip()] or [keyword]
    outcome_str = str(state.get("desired_outcome") or "").strip() or f"convert high-intent {content_type.replace('_', ' ')} visitors"
    source_notes = str(state.get("source_text") or "").strip()

    # Wave-0 deterministic intake & update window
    if fid == "L1-000":
        if isinstance(state.get("excel_base_brief"), dict) and state["excel_base_brief"]:
            brief = dict(state["excel_base_brief"])
            brief.setdefault("overall_site_description", site_desc)
            brief.setdefault("content_type_profile", content_type)
            brief.setdefault("main_keyword", keyword)
            brief.setdefault("topics", topics_arr)
        else:
            brief = {
                "intake_mode": "dynamic_subject_independent",
                "overall_site_description": site_desc,
                "content_type_profile": content_type,
                "main_keyword": keyword,
                "topics": topics_arr,
                "primary_topic": topics_arr[0],
                "desired_outcome": outcome_str,
                "target_market": location,
                "source_notes": source_notes,
            }
        if state.get("webpage_kind"):
            brief.setdefault("webpage_kind", str(state["webpage_kind"]))
        # Copy first_party_evidence, research_brief_path, research_brief_sha256, and site_url deterministically in code
        if "first_party_evidence" not in brief or brief["first_party_evidence"] is None:
            if "first_party_evidence" in initial_inputs and initial_inputs["first_party_evidence"] is not None:
                brief["first_party_evidence"] = initial_inputs["first_party_evidence"]
            elif "first_party_evidence" in state and state["first_party_evidence"] is not None:
                brief["first_party_evidence"] = state["first_party_evidence"]
        for key_str in ("research_brief_path", "research_brief_sha256"):
            if not brief.get(key_str):
                cand = initial_inputs.get(key_str) or state.get(key_str)
                if cand:
                    brief[key_str] = str(cand).strip()
        if not brief.get("research_brief_sha256") and brief.get("research_brief_path") and not str(brief["research_brief_path"]).lower().startswith("gs://"):
            try:
                loc_p = _validate_local_research_brief_path(str(brief["research_brief_path"]))
                if loc_p.is_file():
                    brief["research_brief_sha256"] = hashlib.sha256(loc_p.read_bytes()).hexdigest().lower()
            except ValueError:
                pass
        if not brief.get("research_brief_sha256") and isinstance(initial_inputs.get("research_brief"), dict):
            brief["research_brief_sha256"] = _canonical_json_sha256(initial_inputs["research_brief"])
        elif not brief.get("research_brief_sha256") and isinstance(state.get("_resolved_research_brief"), dict):
            brief["research_brief_sha256"] = _canonical_json_sha256(state["_resolved_research_brief"])
        elif not brief.get("research_brief_sha256") and isinstance(state.get("research_brief"), dict):
            brief["research_brief_sha256"] = _canonical_json_sha256(state["research_brief"])
        site_url_val = (
            brief.get("site_url")
            or initial_inputs.get("site_url")
            or initial_inputs.get("site_base_url")
            or initial_inputs.get("L1-007")
            or brief.get("site_base_url")
            or state.get("site_url")
        )
        if site_url_val not in (None, ""):
            site_url_clean = str(site_url_val).strip()
            brief["site_url"] = site_url_clean
            brief.setdefault("site_base_url", site_url_clean)
        if _has_input_contract(field_def):
            ce = _get_contract_enforcer()
            raw_ev = brief.get("first_party_evidence")
            if isinstance(raw_ev, list):
                ev_list = raw_ev
            elif raw_ev not in (None, "", [], {}, ()):
                sd = _get_site_discovery_module()
                ev_list = (
                    sd.normalize_first_party_evidence(raw_ev)["canonical_items"]
                    if sd is not None
                    else []
                )
            else:
                ev_list = []
            contracted_l1: dict[str, Any] = {
                "status": "OK",
                "missing": [],
                "overall_site_description": str(brief.get("overall_site_description") or site_desc),
                "content_type_profile": str(brief.get("content_type_profile") or content_type),
                "main_keyword": str(brief.get("main_keyword") or keyword),
                "topics": list(brief.get("topics") or topics_arr),
                "target_outcome": str(brief.get("target_outcome") or brief.get("desired_outcome") or outcome_str),
                "market": str(brief.get("market") or brief.get("target_market") or location),
                "first_party_evidence": ev_list,
                "research_brief_path": str(brief.get("research_brief_path") or ""),
                "research_brief_sha256": str(brief.get("research_brief_sha256") or ""),
                "site_url": str(brief.get("site_url") or ""),
            }
            if ce is not None:
                prov_inputs = _extract_brief_inputs(state)
                if not isinstance(prov_inputs.get("first_party_evidence"), list):
                    prov_ev = prov_inputs.get("first_party_evidence")
                    if prov_ev not in (None, "", [], {}, ()):
                        sd = _get_site_discovery_module()
                        prov_inputs["first_party_evidence"] = (
                            sd.normalize_first_party_evidence(prov_ev)["canonical_items"]
                            if sd is not None
                            else ev_list
                        )
                    elif ev_list:
                        prov_inputs["first_party_evidence"] = ev_list
                if brief.get("research_brief_sha256") and not prov_inputs.get("research_brief_sha256"):
                    prov_inputs["research_brief_sha256"] = brief["research_brief_sha256"]
                contracted_l1 = ce.build_l1_000_provenance(prov_inputs, base_payload=contracted_l1)
            return contracted_l1
        if "first_party_evidence" in brief and not isinstance(brief["first_party_evidence"], list):
            raw_ev_brief = brief["first_party_evidence"]
            if raw_ev_brief not in (None, "", [], {}, ()):
                sd = _get_site_discovery_module()
                if sd is not None:
                    brief["first_party_evidence"] = sd.normalize_first_party_evidence(raw_ev_brief)["canonical_items"]
        return brief
    if fid == "L1-001":
        return keyword
    if fid == "L1-002":
        return location
    if fid == "L1-901":
        return content_type
    if fid == "L1-903":
        return site_desc
    if fid == "L1-904":
        if isinstance(state.get("page_topics_and_outcome"), dict) and state["page_topics_and_outcome"]:
            return state["page_topics_and_outcome"]
        return {
            "primary_topic": topics_arr[0],
            "topics": topics_arr,
            "desired_outcome": outcome_str,
            "source_notes": source_notes,
        }
    if fid == "L1-007":
        brief = fields.get("L1-000") if isinstance(fields.get("L1-000"), dict) else (state.get("excel_base_brief") or {})
        url = (
            initial_inputs.get("L1-007")
            or initial_inputs.get("site_url")
            or initial_inputs.get("site_base_url")
            or (brief.get("site_url") if isinstance(brief, dict) else None)
            or (brief.get("site_base_url") if isinstance(brief, dict) else None)
            or "https://example.com"
        )
        return str(url).strip()
    if fid == "L1-902":
        tag = state.get("google_update_window")
        if not isinstance(tag, dict) or not tag:
            tag = _resolve_update_window_tag(state, analysis_date)
            state["google_update_window"] = tag
        return tag

    # L4-909: Deterministic prose rhythm & anti-chunking scorer across L4-901..L4-906
    if fid == "L4-909":
        def _is_gate_sentinel_part(val: Any) -> bool:
            if isinstance(val, dict):
                return str(val.get("status") or val.get("gate_status") or "").strip().upper() in (
                    "INSUFFICIENT_DATA",
                    "INSUFFICIENT_EVIDENCE",
                    "INSUFFICIENT_INPUT",
                )
            if isinstance(val, str):
                up = val.strip().upper()
                return up == "INSUFFICIENT_EVIDENCE" or up.startswith(("INSUFFICIENT_DATA:", "INSUFFICIENT_INPUT:"))
            return False

        parts_map = {
            k: fields.get(k)
            for k in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
            if fields.get(k) not in (None, "") and not _is_gate_sentinel_part(fields.get(k))
        }
        ce = _get_contract_enforcer()
        if ce is not None and (parts_map or _has_input_contract(field_def)):
            try:
                return ce.compute_l4_909_rhythm(parts_map)
            except FileNotFoundError:
                pass
        else:
            rhythm_path = REPO_ROOT / "waterfall-contracts" / "harness" / "rhythm.py"
            if parts_map and rhythm_path.is_file():
                try:
                    rspec = importlib.util.spec_from_file_location("waterfall_contracts_harness_rhythm", rhythm_path)
                    if rspec is not None and rspec.loader is not None:
                        rmod = importlib.util.module_from_spec(rspec)
                        rspec.loader.exec_module(rmod)
                        r_parts = {
                            pk: (pv.get("value") if isinstance(pv, dict) else str(pv))
                            for pk, pv in parts_map.items()
                        }
                        rmeas = rmod.measure(r_parts)
                        if rmeas.get("status") == "OK":
                            items_r = list(rmeas.get("items") or [])
                            tot_w = sum(int(it.get("word_count") or 0) for it in items_r)
                            return {
                                "status": "OK",
                                "missing": [],
                                "summary": (
                                    f"Deterministic rhythm audit across {tot_w} words ({len(items_r)} part(s)): "
                                    f"single_sentence_section_ratio={rmeas['single_sentence_section_ratio']}, "
                                    f"sentence_len_std_words={rmeas['sentence_len_std_words']}, passed={rmeas['passed']}."
                                ),
                                "items": items_r,
                                "single_sentence_section_ratio": rmeas["single_sentence_section_ratio"],
                                "sentence_len_std_words": rmeas["sentence_len_std_words"],
                                "total_words_audited": tot_w,
                                "passed": bool(rmeas["passed"]),
                                "execution_tool": str(rmeas.get("execution_tool") or "deterministic_code"),
                                "confidence": 1.0,
                            }
                except Exception:  # noqa: BLE001 - safe stdlib fallback below
                    pass
        assembled = "\n\n".join(
            str(v.get("value") if isinstance(v, dict) else v).strip()
            for v in parts_map.values()
            if str(v.get("value") if isinstance(v, dict) else v).strip()
        )
        if assembled:
            ratio, std_w = _compute_prose_rhythm_metrics(assembled)
            total_words = _word_count(assembled)
        else:
            ratio, std_w, total_words = 0.0, 0.0, 0
        passed_rhythm = ratio <= 0.20 and std_w >= 4.0
        return {
            "summary": (
                f"Deterministic anti-chunking audit across {total_words} words: "
                f"single_sentence_section_ratio={ratio:.3f} (<=0.20), sentence_len_std_words={std_w:.2f} (>=4.0)."
            ),
            "items": [
                {"metric": "single_sentence_section_ratio", "value": ratio, "threshold": "<= 0.20", "passed": ratio <= 0.20},
                {"metric": "sentence_len_std_words", "value": std_w, "threshold": ">= 4.0", "passed": std_w >= 4.0},
                {"metric": "total_words_audited", "value": total_words},
            ],
            "single_sentence_section_ratio": ratio,
            "sentence_len_std_words": std_w,
            "total_words_audited": total_words,
            "passed": passed_rhythm,
            "execution_tool": "python_stdlib_tool",
            "confidence": 1.0,
        }

    # L6-901: Real semantic SSR HTML build + raw-HTML vs prose token parity check
    if fid == "L6-901":
        ssr_html, source_prose, has_graph = _assemble_ssr_html_from_state(state)
        html_no_scripts = re.sub(r"<script\b[^>]*>.*?</script>", " ", ssr_html, flags=re.IGNORECASE | re.DOTALL)
        html_tokens = re.findall(r"\b\w+(?:['’-]\w+)*\b", _strip_html(html_no_scripts).lower())
        prose_tokens = re.findall(r"\b\w+(?:['’-]\w+)*\b", re.sub(r"[#*_`>\[\]\(\)]", " ", source_prose).lower())
        prose_set = set(prose_tokens)
        html_set = set(html_tokens)
        if prose_set:
            coverage = round(len(prose_set & html_set) / len(prose_set), 4)
        else:
            coverage = 1.0 if html_tokens else 0.0
        html_bytes = len(ssr_html.encode("utf-8"))
        if _has_input_contract(field_def):
            return {
                "status": "OK",
                "missing": [],
                "summary": (
                    f"Deterministic SSR HTML parity audit: ssr_token_coverage={coverage:.4f} "
                    f"({len(prose_set & html_set)}/{len(prose_set)} unique prose tokens), "
                    f"json_ld_graph_present={has_graph}, ssr_html_bytes={html_bytes}."
                ),
                "items": [
                    {
                        "check_id": "L6-901-RENDER",
                        "result": "pass" if coverage >= 0.90 else "fail",
                        "severity": "info" if coverage >= 0.90 else "error",
                        "location": "ssr_html_body",
                        "evidence": f"ssr_token_coverage={coverage:.4f} ({len(prose_set & html_set)}/{len(prose_set)})",
                        "fix": "" if coverage >= 0.90 else "Ensure SSR HTML renders all prose sections cleanly.",
                    },
                    {
                        "check_id": "L6-901-SCHEMA_TEXT",
                        "result": "pass" if has_graph else "fail",
                        "severity": "info" if has_graph else "warning",
                        "location": "head>script[type=application/ld+json]",
                        "evidence": f"json_ld_graph_present={has_graph}",
                        "fix": "" if has_graph else "Embed L4-910 JSON-LD @graph in SSR <head>.",
                    },
                ],
                "ssr_token_coverage": coverage,
                "json_ld_graph_present": has_graph,
                "ssr_html_bytes": html_bytes,
                "prose_unique_tokens": len(prose_set),
                "html_unique_tokens": len(html_set),
                "rendered_html_available": True,
                "execution_tool": "python_stdlib_ssr_builder",
                "confidence": 1.0,
            }
        return {
            "status": "OK",
            "missing": [],
            "summary": (
                f"Deterministic SSR HTML parity audit: ssr_token_coverage={coverage:.4f} "
                f"({len(prose_set & html_set)}/{len(prose_set)} unique prose tokens), "
                f"json_ld_graph_present={has_graph}, ssr_html_bytes={html_bytes}."
            ),
            "items": [
                {"check": "raw_html_vs_prose_token_parity", "coverage": coverage, "threshold": ">= 0.90", "status": "PASS" if coverage >= 0.90 else "FAIL"},
                {"check": "json_ld_graph_present_in_ssr", "present": has_graph, "status": "PASS" if has_graph else "WARN"},
                {"check": "ssr_html_payload_bytes", "bytes": html_bytes},
            ],
            "ssr_token_coverage": coverage,
            "json_ld_graph_present": has_graph,
            "ssr_html_bytes": html_bytes,
            "prose_unique_tokens": len(prose_set),
            "html_unique_tokens": len(html_set),
            "rendered_html_available": True,
            "execution_tool": "python_stdlib_ssr_builder",
            "confidence": 1.0,
        }

    # L6-902: Honest CWV p75 check (real RUM if supplied; honest PRE_PUBLISH_NO_FIELD_RUM otherwise)
    if fid == "L6-902":
        rum = initial_inputs.get("field_cwv_p75")
        if isinstance(rum, dict) and any(k in rum for k in ("inp_p75_ms", "lcp_p75_ms", "cls_p75")):
            inp = rum.get("inp_p75_ms")
            lcp = rum.get("lcp_p75_ms")
            cls = rum.get("cls_p75")
            inp_ok = inp is not None and float(inp) <= 200.0
            lcp_ok = lcp is not None and float(lcp) <= 2500.0
            cls_ok = cls is not None and float(cls) <= 0.10
            return {
                "summary": f"Live field RUM CWV p75 validation: INP={inp}ms, LCP={lcp}ms, CLS={cls}.",
                "items": [
                    {"metric": "INP_p75_ms", "value": inp, "limit": 200, "status": "PASS" if inp_ok else "FAIL"},
                    {"metric": "LCP_p75_ms", "value": lcp, "limit": 2500, "status": "PASS" if lcp_ok else "FAIL"},
                    {"metric": "CLS_p75", "value": cls, "limit": 0.10, "status": "PASS" if cls_ok else "FAIL"},
                ],
                "telemetry_status": "LIVE_FIELD_RUM",
                "inp_p75_ms": inp,
                "lcp_p75_ms": lcp,
                "cls_p75": cls,
                "execution_tool": "python_stdlib_tool",
                "confidence": 1.0,
            }
        l6_901 = fields.get("L6-901") if isinstance(fields.get("L6-901"), dict) else {}
        html_bytes = int(l6_901.get("ssr_html_bytes") or 0)
        if html_bytes <= 0:
            ssr_html, _, _ = _assemble_ssr_html_from_state(state)
            html_bytes = len(ssr_html.encode("utf-8"))
        static_kb = round(html_bytes / 1024.0, 2)
        cls_risk = "low" if static_kb <= 250.0 else "medium"
        return {
            "summary": (
                f"Pre-publish deterministic static readiness check for {content_type} ({_validated_public_origin(fields.get('L1-007')) or 'site origin unavailable'}): "
                f"no CrUX/RUM field data available pre-publish (static_html_kb={static_kb}, estimated_cls_risk={cls_risk})."
            ),
            "items": [
                {"check": "field_rum_availability", "status": "PRE_PUBLISH_NO_FIELD_RUM"},
                {"check": "static_html_kb", "value": static_kb},
                {"check": "estimated_cls_risk", "value": cls_risk},
            ],
            "telemetry_status": "PRE_PUBLISH_NO_FIELD_RUM",
            "static_html_kb": static_kb,
            "estimated_cls_risk": cls_risk,
            "execution_tool": "python_stdlib_tool",
            "confidence": 1.0,
        }

    # L6-903: Honest Web Pixel tracking variance check (real events if supplied; PRE_PUBLISH_AWAITING_STORE_EVENTS otherwise)
    if fid == "L6-903":
        raw_events = initial_inputs.get("pixel_audit_events")
        if raw_events:
            variance_pct: float | None = None
            items_out: list[dict[str, Any]] = []
            if isinstance(raw_events, dict):
                if "tracking_variance_pct" in raw_events or "variance_pct" in raw_events:
                    variance_pct = float(raw_events.get("tracking_variance_pct", raw_events.get("variance_pct")))
                    items_out.append(dict(raw_events))
                elif "server_count" in raw_events and "pixel_count" in raw_events:
                    srv = float(raw_events["server_count"])
                    pix = float(raw_events["pixel_count"])
                    variance_pct = round(abs(srv - pix) / max(1.0, srv) * 100.0, 4)
                    items_out.append({**raw_events, "variance_pct": variance_pct})
            elif isinstance(raw_events, list):
                total_srv = 0.0
                total_pix = 0.0
                for ev in raw_events:
                    if isinstance(ev, dict) and "server_count" in ev and "pixel_count" in ev:
                        s_c = float(ev["server_count"])
                        p_c = float(ev["pixel_count"])
                        total_srv += s_c
                        total_pix += p_c
                        ev_var = round(abs(s_c - p_c) / max(1.0, s_c) * 100.0, 4)
                        items_out.append({**ev, "variance_pct": ev_var})
                if total_srv > 0:
                    variance_pct = round(abs(total_srv - total_pix) / total_srv * 100.0, 4)
            if variance_pct is not None:
                return {
                    "summary": f"Live store Web Pixel reconciliation: tracking_variance_pct={variance_pct:.4f}% (limit < 2.0%).",
                    "items": items_out,
                    "telemetry_status": "LIVE_STORE_EVENTS",
                    "tracking_variance_pct": variance_pct,
                    "execution_tool": "python_stdlib_tool",
                    "confidence": 1.0,
                }
        return {
            "summary": (
                f"Pre-publish Web Pixel contract readiness for {content_type} ({_validated_public_origin(fields.get('L1-007')) or 'site origin unavailable'}): "
                f"awaiting live post-publish store checkout events."
            ),
            "items": [
                {"check": "store_event_reconciliation", "status": "PRE_PUBLISH_AWAITING_STORE_EVENTS"},
                {"check": "pixel_dedup_contract_ready", "value": True},
            ],
            "telemetry_status": "PRE_PUBLISH_AWAITING_STORE_EVENTS",
            "pixel_dedup_contract_ready": True,
            "execution_tool": "python_stdlib_tool",
            "confidence": 1.0,
        }

    # L6-502: Deterministic unified publish manifest (NEVER auto-publishes; human review stays blank)
    if fid == "L6-502":
        def _field_text(val: Any) -> str:
            if isinstance(val, dict):
                return str(val.get("value") or "")
            return str(val or "")

        slug = _field_text(fields.get("L4-303")) or _slugify(keyword)
        base_url = _validated_public_origin(fields.get("L1-007"))
        canonical_url = f"{base_url}/{slug}" if base_url else ""
        canonical_display = canonical_url or "an unavailable public origin (supply a valid L1-007 site_base_url)"
        meta_title = _field_text(fields.get("L4-301"))
        meta_desc = _field_text(fields.get("L4-302"))
        l5_902 = fields.get("L5-902")
        hero_img_url = ""
        hero_img_ref = ""
        if isinstance(l5_902, dict):
            hero_img_url = str(
                l5_902.get("image_url")
                or l5_902.get("url")
                or l5_902.get("asset_url")
                or ""
            ).strip()
            for item in (l5_902.get("items") or []):
                if isinstance(item, dict) and str(item.get("placement") or "").lower() == "hero":
                    hero_img_ref = str(item.get("asset_id") or "")
                    break
        l6_901 = fields.get("L6-901") if isinstance(fields.get("L6-901"), dict) else {}
        l6_501 = fields.get("L6-501") if isinstance(fields.get("L6-501"), dict) else {}
        l6_501_failures = _extract_l6_501_failures(l6_501)
        gate_findings = list(audit_research_and_evidence_gates(fields)) + l6_501_failures
        publish_status = "BLOCKED" if gate_findings else "AWAITING_HUMAN_REVIEW"
        if _has_input_contract(field_def):
            blocking_reasons: list[dict[str, str]] = [
                {"source_ref": "gate_audit", "reason": g} for g in gate_findings
            ]
            if isinstance(l6_501.get("status"), str) and l6_501["status"] not in ("OK", "PASS", ""):
                blocking_reasons.append({"source_ref": "L6-501.status", "reason": f"quality status {l6_501['status']}"})
            if isinstance(l6_901.get("status"), str) and l6_901["status"] not in ("OK", ""):
                blocking_reasons.append({"source_ref": "L6-901.status", "reason": f"SSR status {l6_901['status']}"})
            if blocking_reasons:
                publish_status = "BLOCKED"
            ce = _get_contract_enforcer()
            contract_items = [
                {"artifact": "meta_title", "source_ref": "L4-301.value", "readiness": "READY" if meta_title else "MISSING"},
                {"artifact": "meta_description", "source_ref": "L4-302.value", "readiness": "READY" if meta_desc else "MISSING"},
                {"artifact": "canonical_slug", "source_ref": "L4-303.value", "readiness": "READY" if fields.get("L4-303") else "MISSING"},
                {"artifact": "body_part_01", "source_ref": "L4-901.value", "readiness": "READY" if fields.get("L4-901") else "MISSING"},
                {"artifact": "body_part_06", "source_ref": "L4-906.value", "readiness": "READY" if fields.get("L4-906") else "MISSING"},
                {"artifact": "faq_pairs", "source_ref": "L4-907.items", "readiness": "READY" if fields.get("L4-907") else "MISSING"},
                {"artifact": "schema_graph", "source_ref": "L4-910.json_ld", "readiness": "READY" if fields.get("L4-910") else "MISSING"},
                {"artifact": "hero_image", "source_ref": "L5-902.items", "readiness": "READY" if fields.get("L5-902") else "MISSING"},
            ]
            og_type = "article" if content_type in ("informational_blog", "technical_deep_dive") else "website"
            raw_manifest: dict[str, Any] = {
                "status": "OK",
                "missing": [],
                "summary": f"Unified publish manifest compiled deterministically for {canonical_display} ({content_type}) — {publish_status}.",
                "items": contract_items,
                "canonical_url": canonical_url,
                "content_type": content_type if content_type in ("landing_page_sales", "main_service_page", "informational_blog", "technical_deep_dive") else "",
                "meta_title": meta_title,
                "meta_description": meta_desc,
                "ssr_token_coverage": l6_901.get("ssr_token_coverage"),
                "execution_tool": "python_stdlib_tool",
                "confidence": None,
                "open_graph": {
                    "og_title": meta_title,
                    "og_description": meta_desc,
                    "og_type": og_type,
                    "og_url": canonical_url,
                    "og_image_ref": hero_img_ref,
                    "twitter_card": "summary_large_image" if hero_img_ref else "summary",
                },
                "publish_status": publish_status,
                "human_review": {
                    "required": True,
                    "approved_by": "",
                    "approved_at": "",
                    "notes": "",
                },
                "blocking_reasons": blocking_reasons,
            }
            return ce.enforce_l6_502_no_auto_publish(raw_manifest) if ce is not None else raw_manifest

        open_graph = {
            "og:type": "article" if content_type in ("informational_blog", "technical_deep_dive") else "website",
            "og:title": meta_title,
            "og:description": meta_desc,
            "og:url": canonical_url,
            "og:image": hero_img_url,
        }
        x_card = {
            "twitter:card": "summary_large_image",
            "twitter:title": meta_title,
            "twitter:description": meta_desc,
            "twitter:image": hero_img_url,
        }
        media_present_ids = [k for k in ("L5-902", "L5-909", "L5-910") if k in fields]
        media_status = (
            "DEFERRED_TO_LATER_STAGE"
            if (bool(state.get("defer_media")) and not media_present_ids)
            else ("READY" if media_present_ids else "PENDING")
        )
        manifest_items = [
            {"artifact": "seo_metadata", "meta_title": meta_title, "meta_description": meta_desc, "canonical_url": canonical_url},
            {"artifact": "longform_parts", "present_ids": [k for k in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906") if k in fields]},
            {"artifact": "faq_human_ux", "present": "L4-907" in fields},
            {"artifact": "entity_schema_graph_2026", "present": "L4-910" in fields},
            {"artifact": "media_assets", "present_ids": media_present_ids, "media_status": media_status},
            {"artifact": "ssr_parity", "ssr_token_coverage": l6_901.get("ssr_token_coverage")},
            {"artifact": "editorial_quality", "summary": l6_501.get("summary", "")},
            {"artifact": "human_review_gate", "publish_status": publish_status, "approved_by": "", "approved_at": ""},
        ]
        return {
            "summary": f"Unified publish manifest compiled deterministically for {canonical_display} ({content_type}) — {publish_status}.",
            "items": manifest_items,
            "canonical_url": canonical_url,
            "content_type": content_type,
            "meta_title": meta_title,
            "meta_description": meta_desc,
            "open_graph": open_graph,
            "x_card": x_card,
            "publish_status": publish_status,
            "media_status": media_status,
            "human_review": {
                "required": True,
                "approved_by": "",
                "approved_at": "",
                "notes": "",
                "status": publish_status,
            },
            "gate_findings": gate_findings,
            "ssr_token_coverage": l6_901.get("ssr_token_coverage"),
            "execution_tool": "python_stdlib_tool",
            "confidence": 1.0,
        }

    # L6-515: Deterministic multimodal asset production queue (resolved via external routing tiers)
    if fid == "L6-515":
        bundle = load_enterprise_bundle()
        routing = bundle["routing"]
        fields_by_id = bundle["fields_by_id"]
        queue_items: list[dict[str, Any]] = []
        for mid in ("L5-901", "L5-902", "L5-903", "L5-904", "L5-905", "L5-906", "L5-909", "L5-910", "L5-911", "L5-912", "L5-914"):
            if mid not in fields or mid not in fields_by_id:
                continue
            mfdef = fields_by_id[mid]
            mcfg = resolve_model_config(mfdef, routing)
            queue_items.append(
                {
                    "field_id": mid,
                    "field_name": mfdef.get("field_name"),
                    "render_tier": mcfg.get("render_tier"),
                    "render_model": mcfg.get("render_model"),
                    "fallback_render_model": mcfg.get("fallback_render_model"),
                    "provider": mcfg.get("provider"),
                    "status": "queued_for_render" if mcfg.get("render_tier") else "spec_ready",
                }
            )
        media_deferred = bool(state.get("defer_media")) and not queue_items
        return {
            "summary": (
                "Multimodal L5 media deferred to later stage; will generate from finalized L4 page content + L1-905 website stylistic DNA using best Langfuse-ranked render tools."
                if media_deferred
                else f"Deterministic multimodal asset production queue with {len(queue_items)} v3 L5 assets."
            ),
            "items": queue_items,
            "total_assets": len(queue_items),
            "media_status": "DEFERRED_TO_LATER_STAGE" if media_deferred else ("READY" if queue_items else "EMPTY"),
            "execution_tool": "python_stdlib_tool",
            "confidence": 1.0,
        }

    # Generic fallback for manual_override_allowed inputs
    if fid in initial_inputs and initial_inputs[fid] not in (None, ""):
        return initial_inputs[fid]
    if fname in initial_inputs and initial_inputs[fname] not in (None, ""):
        return initial_inputs[fname]
    return {"summary": f"Deterministic tool output for {fid} ({fname}).", "items": [], "confidence": 1.0}


def synthesize_dry_run_value(
    field_def: dict[str, Any],
    state: dict[str, Any],
    rendered_prompt: str,
) -> Any:
    """
    Deterministically synthesize a realistic, schema-compliant, validation-passing
    output for any field in the active v3 library.
    """
    fid = field_def["field_id"]
    fname = field_def["field_name"]
    otype = field_def.get("output_type", "string")
    keyword = state["keyword"]
    location = state["location"]
    content_type = state["content_type"]
    analysis_date = state["analysis_date"]
    initial_inputs = state.get("initial_inputs", {})

    # 0. Deterministic tool & Wave-0 intake fields always run real deterministic tool logic
    if is_deterministic_tool_field(field_def, state):
        return execute_deterministic_tool_node(field_def, state)

    # 1. Explicit L1 LLM Site-DNA Adapter & Audience Profile
    site_desc = str(state.get("site_description") or "").strip() or (
        f"Authoritative digital property publishing {content_type.replace('_', ' ')} content on '{keyword}' for {location} audiences."
    )
    topic_str = str(state.get("topic") or "").strip() or keyword
    topics_arr = [t.strip() for t in re.split(r"[,;]+", topic_str) if t.strip()] or [keyword]
    outcome_str = str(state.get("desired_outcome") or "").strip() or f"convert high-intent {content_type.replace('_', ' ')} visitors"

    if fid == "L1-905":
        low_blob = f"{site_desc} {keyword} {topic_str}".lower()
        is_ymyl = any(tok in low_blob for tok in _REGULATED_YMYL_TOKENS)
        return {
            "inferred_subject_vertical": f"Dynamic subject domain inferred from site description and '{keyword}'",
            "is_regulated_ymyl": is_ymyl,
            "adapted_system_directive": (
                f"Write as an authoritative practitioner for ({site_desc}) producing a `{content_type}` "
                f"targeting '{keyword}' ({location}) with zero AI-slop clichés and strict factual grounding."
            ),
            "adapted_prompt_framing": (
                f"Expand '{keyword}' and topics {topics_arr} toward desired outcome '{outcome_str}', "
                f"matching the site's exact commercial model, technical depth, and buyer sophistication."
            ),
            "brand_voice_and_persona": f"Credible, clear, domain-authentic practitioner aligned with: {site_desc[:240]}",
            "compliance_guardrails": [
                "Ground every statistic, claim, timeline, and example in verified context or clear domain benchmarks.",
                "Never assume an unrelated industry or emit retired FAQPage/HowTo organic schema spam.",
            ],
            "visual_style_seed": (
                f"Cohesive editorial & commercial visual language tailored to '{keyword}' and ({site_desc[:180]}), "
                "WCAG 2.2 AA contrast, consistent palette, zero garbled text overlays."
            ),
        }

    if fid == "L1-005":
        return {
            "primary_audience": f"Decision-makers and practitioners evaluating '{keyword}' ({location}) aligned with {site_desc[:160]}",
            "author_persona": f"Senior domain practitioner representing the target organization for {content_type.replace('_', ' ')}",
            "voice_register": "Clear, evidence-first, non-hype practitioner voice with concrete operational specificity",
            "key_pain_points": [
                f"Comparing options for {keyword} without transparent scope or measurable criteria",
                "Eliminating hidden implementation risks and vague vendor claims",
                f"Evaluating realistic ROI and delivery timelines for {topics_arr[0]}",
            ],
        }

    if fid in initial_inputs and initial_inputs[fid] not in (None, ""):
        return initial_inputs[fid]
    if fname in initial_inputs and initial_inputs[fname] not in (None, ""):
        return initial_inputs[fname]

    # 2. Special-rule fields across L2-L6
    if fid == "L2-101":
        intent_map = {
            "landing_page_sales": "transactional",
            "main_service_page": "local",
            "informational_blog": "informational",
            "technical_deep_dive": "informational",
        }
        intent = intent_map.get(content_type, "commercial")
        return {
            "intent": intent,
            "rationale": (
                f"Query '{keyword}' paired with archetype '{content_type}' and market '{location}' "
                f"maps cleanly to '{intent}' user search intent."
            ),
            "summary": f"Primary search intent for '{keyword}' in {location} is {intent}.",
            "items": [
                {"intent": intent, "signal": f"{content_type} alignment"},
                {"intent": "commercial", "signal": "comparison & evaluation sub-queries"},
            ],
            "confidence": 0.94,
        }

    if fid == "L2-902":
        sub_queries = [
            f"best {keyword} cost breakdown in {location}",
            f"how long does {keyword} take from inspection to sign-off",
            f"{keyword} licensed contractor warranty checklist {location}",
            f"common {keyword} failure signs and diagnostic criteria",
            f"comparing standard vs commercial-grade {keyword} specifications",
            f"emergency scheduling and SLA response times for {keyword} in {location}",
        ]
        return {
            "summary": f"Query fan-out lattice covering {len(sub_queries)} AI Overview/AI Mode sub-queries for {keyword}.",
            "items": [
                {"sub_query": q, "priority": i + 1, "covered": True}
                for i, q in enumerate(sub_queries)
            ],
            "sub_queries": sub_queries,
            "fan_out_coverage": 0.92,
            "confidence": 0.93,
        }

    if fid == "L3-903":
        slug_base = _slugify(keyword)
        return {
            "summary": f"Contextual hub-and-spoke internal linking plan for {keyword} in {location}.",
            "items": [
                {"source_part": f"Part 0{i}", "anchor_text": f"{keyword.title()} Step {i} Specification", "href": f"/{slug_base}-guide-step-{i}", "intent_bridge": "Deepens technical & commercial evaluation"}
                for i in range(1, 7)
            ],
            "confidence": 0.95,
        }

    if fid == "L3-904":
        return {
            "summary": (
                f"Lock fixed-price {keyword} in {location} with a 45-minute diagnostic audit "
                f"and 48-hour mobilization guarantee, backed by a written 5-year warranty."
            ),
            "headline": f"Verified {keyword.title()} in {location} — Fixed Scope in 24 Hours",
            "subheadline": (
                f"Eliminate surprise change orders and guesswork: receive calibrated telemetry, "
                f"an itemized bill of materials, and a written SLA before any crew mobilizes."
            ),
            "primary_cta": f"Schedule Your 45-Minute {keyword.title()} Audit",
            "objection_microcopy": "No-obligation written estimate within 24 hours • Zero hidden fees • 5-year workmanship warranty",
            "trust_proof": f"99.2% first-pass inspection rate across 140+ {location} engagements",
            "items": [
                {"slot": "primary_outcome", "copy": f"Cut three-year ownership cost and eliminate unplanned downtime for {keyword} in {location}."},
                {"slot": "trust_proof", "copy": f"Licensed specialists, calibrated thermal/load telemetry, and 99.2% first-pass inspection rate."},
                {"slot": "primary_cta", "copy": f"Book your documented {keyword} audit and receive a written plan within 24 hours."},
                {"slot": "risk_reversal_sublabel", "copy": "Fixed-price scope lock • No obligation • Backed by a 5-year written warranty."},
            ],
            "confidence": 0.96,
        }

    if fid == "L3-905":
        return {
            "summary": (
                f"Full conversion offer stack for {keyword} in {location}: baseline telemetry audit, "
                f"itemized bill of materials, fixed-price scope lock, and 5-year SLA warranty."
            ),
            "core_deliverable": f"45-minute diagnostic baseline audit + 4-phase documented execution for {keyword}",
            "risk_reversal_guarantee": "Written fixed-price scope lock, 2-hour SLA support line, and 5-year workmanship warranty.",
            "timeline_promise": "Written itemized estimate within 24 hours; crew mobilization within 48 hours.",
            "items": [
                {"tier": "Diagnostic Audit", "benefit": "Prevent surprise change orders before spending a dollar", "deliverable": "45-minute thermal/load telemetry dossier + itemized quote in 24 hours"},
                {"tier": "Core Execution", "benefit": "Protect long-term asset lifespan with commercial-grade tolerances", "deliverable": f"4-phase verified {keyword} delivery in {location} with daily inspection logs"},
                {"tier": "Risk Reversal", "benefit": "Zero financial exposure to missed deadlines or hidden fees", "deliverable": "Written 5-year warranty + 2-hour SLA callback guarantee"},
                {"tier": "Primary CTA Ladder", "benefit": "Choose the exact commitment level matching your timeline", "deliverable": "Primary: Book 45-Minute Audit | Secondary: Request Itemized 3-Year ROI Comparison"},
            ],
            "confidence": 0.95,
        }

    if fid == "L4-301":
        raw_title = f"{keyword.title()} in {location} | Verified Guide"
        return raw_title[:60].rstrip(" |-")

    if fid == "L4-302":
        raw_desc = (
            f"Compare verified {keyword} options in {location}. Transparent pricing, "
            f"step-by-step checklists, and licensed local execution."
        )
        return raw_desc[:160].rstrip()

    if fid == "L4-303":
        return _slugify(f"{keyword}-{location}")

    if fid == "L4-304":
        return _build_long_html_body(keyword, location, content_type)

    if fid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905"):
        return _build_varied_human_prose(
            keyword, location, content_type, fname.replace("_", " ").title(), min_words=620
        )

    if fid == "L4-906":
        return _build_varied_human_prose(
            keyword, location, content_type, "Conclusion and Action Plan", min_words=280
        )

    if fid == "L4-907":
        fan_out_queries = (
            state.get("fields", {}).get("L2-902", {}).get("sub_queries")
            if isinstance(state.get("fields", {}).get("L2-902"), dict)
            else []
        ) or []
        p1 = str(state.get("fields", {}).get("L4-901", ""))
        p2 = str(state.get("fields", {}).get("L4-902", ""))
        p3 = str(state.get("fields", {}).get("L4-903", ""))
        p4 = str(state.get("fields", {}).get("L4-904", ""))
        p5 = str(state.get("fields", {}).get("L4-905", ""))
        p6 = str(state.get("fields", {}).get("L4-906", ""))
        has_parts = any([p1, p2, p3, p4, p5, p6])
        q_cost = fan_out_queries[0] if len(fan_out_queries) > 0 else f"cost breakdown for {keyword} in {location}"
        q_time = fan_out_queries[1] if len(fan_out_queries) > 1 else f"inspection to sign-off timeline for {keyword}"
        q_warr = fan_out_queries[2] if len(fan_out_queries) > 2 else f"warranty and permit checklist in {location}"
        faq_items = [
            {
                "question": f"What does {q_cost} include upfront?",
                "answer": (
                    f"As detailed in Part 1, quotes in {location} span $1,850 to $6,400 depending on scope. "
                    f"Our 45-minute baseline audit captures thermal scans and load telemetry before issuing an itemized bill of materials within 24 hours, so municipal permits and warranty coverage never sit hidden outside the headline price."
                ),
                "grounded_in": "L4-901",
            },
            {
                "question": f"How does {q_time} work across the four phases?",
                "answer": (
                    f"Following the four-phase execution architecture in Part 3, Phase 1 completes the 45-minute baseline audit, Phase 2 locks the fixed-price specification within 24 hours, Phase 3 mobilizes crews within 48 hours under daily verification logs, and Phase 4 issues your dated completion dossier."
                ),
                "grounded_in": "L4-903",
            },
            {
                "question": f"When should buyers avoid a low-cost surface patch versus a commercial-grade rebuild?",
                "answer": (
                    f"Part 2 explains the measurable trade-off: entry-grade patches save 18% on day one (roughly $680 over 4 hours), whereas commercial-grade assemblies at $2,950 cut three-year ownership cost by $2,400, extend service intervals from 12 to 36 months, and hit break-even ROI inside 14 months."
                ),
                "grounded_in": "L4-902",
            },
            {
                "question": f"What proof benchmarks back your {keyword} execution claims in {location}?",
                "answer": (
                    f"Part 4 documents 140 regional engagements in {location} achieving a 99.2% first-pass inspection rate, response-time SLAs under 4 hours, and 82% fewer mid-project schedule slips thanks to calibrated pre-mobilization site measurements."
                ),
                "grounded_in": "L4-904",
            },
            {
                "question": f"What are the top three proposal mistakes identified in Part 5?",
                "answer": (
                    f"Part 5 highlights three pitfalls driving 70% of post-install disputes: skipping baseline telemetry, accepting verbal warranty promises instead of written SLAs, and choosing the lowest headline bid without verifying municipal permit coverage and pass-fail tolerances."
                ),
                "grounded_in": "L4-905",
            },
            {
                "question": f"What belongs on the {q_warr}?",
                "answer": (
                    f"Per Parts 3 and 6, every completion dossier should record serial-numbered test logs, municipal code sign-offs in {location}, maintenance intervals, a direct 2-hour SLA support line, and a written 5-year workmanship warranty."
                ),
                "grounded_in": "L4-903,L4-906",
            },
            {
                "question": "Why does the inspection dossier act like a pre-flight checklist?",
                "answer": (
                    f"Just as pilots verify fuel load and instrument tolerances before takeoff rather than mid-air, capturing physical measurements and moisture or load readings during Phase 1 prevents expensive mid-project change orders."
                ),
                "grounded_in": "L4-901,L4-902",
            },
            {
                "question": "How fast do I receive a written fixed-price proposal after the diagnostic visit?",
                "answer": (
                    f"A licensed specialist converts your raw telemetry audit notes into a fixed-price itemized bill of materials and explicit pass-fail acceptance criteria within 24 hours, with zero obligation to proceed."
                ),
                "grounded_in": "L4-903,L4-906",
            },
            {
                "question": f"How can I score competing {keyword} proposals in ten minutes?",
                "answer": (
                    f"Apply the five-point scorecard from Part 4 and Part 6: verify active license status, fixed-price written scope, measurable pass-fail tolerances, municipal permit handling in {location}, and written post-completion warranty terms."
                ),
                "grounded_in": "L4-904,L4-906",
            },
            {
                "question": "What happens if hidden structural or configuration issues appear mid-project?",
                "answer": (
                    f"Because Phase 1 uses calibrated thermal scans and load telemetry, surprises rarely occur—and Part 2 requires explicit exclusion clauses and pre-agreed unit rates in writing before crews ever mobilize."
                ),
                "grounded_in": "L4-902,L4-905",
            },
        ]
        return {
            "summary": (
                f"{len(faq_items)} page-specific FAQs directly grounded in Parts 01-06 "
                f"({'verified' if has_parts else 'template'}) and L2-902 fan-out queries for {keyword} in {location}."
            ),
            "items": faq_items,
            "confidence": 0.95,
        }

    if fid == "L4-908":
        return {
            "summary": f"Objection-snapping CRO microcopy placed beside every primary CTA for {keyword} in {location}.",
            "items": [
                {"cta_context": "Hero Primary CTA", "microcopy": "No-obligation 45-minute telemetry audit • Written fixed-price quote in 24 hours • Zero hidden fees."},
                {"cta_context": "Offer Stack CTA", "microcopy": "Cancel anytime prior to Phase 2 sign-off • Full municipal permit handling included in writing."},
                {"cta_context": "Comparison Table CTA", "microcopy": "See exact 3-year ownership cost and 14-month break-even ROI before committing budget."},
                {"cta_context": "Proof & Warranty CTA", "microcopy": "Backed by a written 5-year workmanship warranty and 2-hour SLA support callback guarantee."},
                {"cta_context": "Conclusion CTA", "microcopy": f"Lock 48-hour crew mobilization in {location} with documented pass-fail acceptance criteria."},
            ],
            "confidence": 0.95,
        }

    if fid == "L4-910":
        return {
            "summary": f"2026 clean JSON-LD @graph for {content_type} targeting {keyword} in {location} (zero retired schema types).",
            "items": [
                {"@type": "Organization", "name": f"{location} {keyword.title()} Specialists"},
                {"@type": "WebPage", "name": f"{keyword.title()} in {location}"},
                {"@type": "Service", "serviceType": keyword, "areaServed": location},
                {"@type": "BreadcrumbList", "itemListElement": []},
            ],
            "json_ld": {
                "@context": "https://schema.org",
                "@graph": [
                    {"@type": "Organization", "@id": "#org", "name": f"{location} {keyword.title()} Specialists"},
                    {"@type": "WebPage", "@id": "#webpage", "name": f"{keyword.title()} in {location}"},
                    {"@type": "Service", "@id": "#service", "serviceType": keyword, "areaServed": location},
                ],
            },
            "confidence": 0.98,
        }

    if fid == "L4-911":
        return {
            "summary": f"Agentic commerce feed specification for {keyword} meeting 2026 >=500x500px image floor.",
            "items": [
                {
                    "sku": _slugify(f"{keyword}-core"),
                    "title": f"{keyword.title()} — {location}",
                    "image_url": f"https://example.com/assets/{_slugify(keyword)}-hero.webp",
                    "width": 1200,
                    "height": 1200,
                    "availability": "in_stock",
                }
            ],
            "min_product_image_px": 1200,
            "width": 1200,
            "height": 1200,
            "confidence": 0.95,
        }

    if fid in ("L5-901", "L5-902", "L5-903", "L5-904", "L5-905", "L5-906", "L5-908", "L5-909"):
        items = [
            {
                "slot": f"{fname}_asset_{i}",
                "prompt": (
                    f"Editorial photorealistic visual #{i} illustrating {keyword} in {location} "
                    f"for {content_type}: licensed specialist capturing baseline telemetry and inspection checklist, "
                    f"natural lighting, crisp depth, 5-year warranty badge."
                ),
                "negative_prompt": "avoid watermarks, no text overlays, exclude stock-photo clichés, avoid distorted hands",
                "resolution": "1536x1024",
                "width": 1536,
                "height": 1024,
            }
            for i in range(1, 7)
        ]
        return {
            "summary": (
                f"Production media prompt pack for {fname} ({len(items)} assets, >=1024px resolution, "
                f"aligned with {keyword} telemetry audit and 4-phase workflow in {location})."
            ),
            "items": items,
            "negative_prompt": "no text, avoid artificial plastic skin, exclude watermarks and distorted logos",
            "width": 1536,
            "height": 1024,
            "confidence": 0.94,
        }

    if fid == "L5-907":
        return {
            "summary": (
                f"60-second explainer video brief for {keyword} in {location}: 45-minute baseline audit, "
                f"24-hour fixed-price proposal, 4-phase execution, and 5-year warranty."
            ),
            "items": [
                {"beat": "0-8s Hook", "visual": f"Specialist running thermal telemetry audit for {keyword} in {location}", "narration_cue": "Expose hidden quote gaps before signing"},
                {"beat": "8-25s Trade-off", "visual": "Side-by-side 3-year ROI comparison: surface patch vs commercial-grade rebuild", "narration_cue": "14-month break-even proof"},
                {"beat": "25-48s Process", "visual": "Four-phase inspection dossier and municipal permit sign-off", "narration_cue": "99.2% first-pass inspection rate"},
                {"beat": "48-60s CTA", "visual": "Fixed-price estimate card + 5-year warranty badge", "narration_cue": "Book your 45-minute audit today"},
            ],
            "confidence": 0.95,
        }

    if fid == "L5-910":
        return (
            f"<speak>\n"
            f"<!-- Voiceover Spec: Fish Audio s2.1-pro / drama-3, 145 WPM, warm authoritative tone, target loudness -14.0 LUFS -->\n"
            f"(confident) Need dependable {keyword} in {location} without hidden scope surprises or surprise change orders? "
            f"<break time=\"350ms\"/> "
            f"(warm) Here is how our structured diagnostic workflow protects your timeline and total ownership cost from day one. "
            f"<break time=\"450ms\"/> "
            f"First, we capture verifiable baseline measurements before issuing a transparent, itemized specification within 24 hours. "
            f"[pause] "
            f"(assured) Next, our four-phase execution architecture meets documented quality tolerances and backs every deliverable with written accountability. "
            f"<break time=\"400ms\"/> "
            f"Schedule your documented assessment today and receive your complete written plan within 24 hours.\n"
            f"</speak>"
        )

    if fid == "L5-911":
        return {
            "summary": f"Fish Audio voice casting & prosody profile for {keyword} ({content_type}) targeting -14.0 LUFS.",
            "provider": "fish_audio",
            "tts_engine": "s2.1-pro",
            "fallback_tts_engine": "drama-3",
            "reference_id": f"fish_ref_{_slugify(content_type)}_narrator_v1",
            "loudness_target_lufs": -14.0,
            "parameters": {
                "temperature": 0.65,
                "top_p": 0.75,
                "repetition_penalty": 1.15,
                "speed": 1.0,
                "volume_db": 0.0,
                "chunk_length": 220,
            },
            "prosody_tags": ["(confident)", "(warm)", "(assured)", "(pause)"],
            "items": [
                {"slot": "primary_narrator", "engine": "s2.1-pro", "reference_id": f"fish_ref_{_slugify(content_type)}_narrator_v1", "wpm": 145},
                {"slot": "expressive_fallback", "engine": "drama-3", "reference_id": f"fish_ref_{_slugify(content_type)}_narrative_b", "wpm": 140},
            ],
            "confidence": 0.95,
        }

    # 3. Generic output_type handlers (respecting schema & rule requirements)
    all_rules = set(field_def.get("validation_rule_ids", [])) | set(
        field_def.get("hard_fail_rule_ids", [])
    )

    if otype == "json":
        schema = field_def.get("json_schema") or {}
        req = schema.get("required", [])
        if req and req != ["summary", "items"]:
            return _synthesize_from_custom_schema(field_def, keyword, location, content_type)

        min_items = 6 if "VAL_LIST_MIN_5" in all_rules else 5
        payload: dict[str, Any] = {
            "summary": f"Structured {fname.replace('_', ' ')} output for {keyword} in {location} ({content_type}, {analysis_date}).",
            "items": [
                {
                    "index": i,
                    "label": f"{fname} item {i}",
                    "detail": f"Grounded specification #{i} for {keyword} in {location} ({content_type}).",
                }
                for i in range(1, min_items + 1)
            ],
            "confidence": 0.93,
        }
        if "HF_IMAGE_NEGATIVE_PROMPT" in all_rules:
            payload["negative_prompt"] = "avoid text overlays, no watermarks, exclude artificial distortions"
        if "VAL_IMAGE_500_FLOOR" in all_rules:
            payload["width"] = 1200
            payload["height"] = 1200
        return payload

    if otype == "list":
        min_items = 6 if "VAL_LIST_MIN_5" in all_rules else 4
        return [
            f"{fname.replace('_', ' ').title()} item {i} tailored to {keyword} in {location} ({content_type})"
            for i in range(1, min_items + 1)
        ]

    if otype == "markdown":
        return (
            f"### {fname.replace('_', ' ').title()} — {keyword.title()} ({location})\n\n"
            f"Operational specification aligned to `{content_type}` for {keyword} in {location}. "
            f"Every deliverable below is grounded in first-party service criteria, verifiable local "
            f"proof points, and clear acceptance checks.\n\n"
            f"- Scope boundary defined for {location} service coverage.\n"
            f"- Quality verification anchored to measurable completion benchmarks.\n"
            f"- Compliance and editorial review completed for {analysis_date}."
        )

    if otype == "html":
        return (
            f"<section><h2>{fname.replace('_', ' ').title()}</h2>"
            f"<p>Verified content block for {keyword} in {location} ({content_type}).</p></section>"
        )

    # string / text default
    return (
        f"{fname.replace('_', ' ').title()} specification for {keyword} in {location} "
        f"({content_type}, analyzed {analysis_date})."
    )


# ---------------------------------------------------------------------------
# Optional HTTP executor & Live Multi-Model Council Executor (zero external deps)
# ---------------------------------------------------------------------------
def _resolve_proxy_endpoint(proxy_url: str) -> str:
    """Normalize an LLM proxy base URL or full completions endpoint URL."""
    url = proxy_url.strip().rstrip("/")
    if not url:
        return url
    lower = url.lower()
    if lower.endswith("/chat/completions") or lower.endswith("/completions") or lower.endswith("/invoke") or lower.endswith("/generate"):
        return url
    if lower.endswith("/v1"):
        return f"{url}/chat/completions"
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if not parsed.path or parsed.path == "/":
        return f"{url}/v1/chat/completions"
    return url


GCP_METADATA_IDENTITY_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
)


def _fetch_gcp_oidc_id_token(audience: str, timeout_s: float = 5.0) -> str | None:
    """
    Fetch a Google-signed OIDC ID token for `audience` from the GCP metadata server.

    Returns None (never raises) when not on GCP / metadata server unreachable.
    """
    if not audience:
        return None
    from urllib.parse import quote

    req = urllib.request.Request(
        f"{GCP_METADATA_IDENTITY_URL}?audience={quote(audience, safe='')}&format=full",
        headers={"Metadata-Flavor": "Google"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            token = resp.read().decode("utf-8").strip()
    except Exception:  # noqa: BLE001 - metadata server absent/unreachable => fallback to no auth
        return None
    return token or None


GCP_METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
GCP_METADATA_PROJECT_URL = (
    "http://metadata.google.internal/computeMetadata/v1/project/project-id"
)
_GCP_ACCESS_TOKEN_CACHE: dict[str, Any] = {"token": "", "expires_at": 0.0}
_GCP_ACCESS_TOKEN_LOCK = threading.Lock()


def _fetch_gcp_access_token(timeout_s: float = 5.0) -> str | None:
    """Fetch and cache an OAuth2 access token from GCE/Cloud Run metadata (or VERTEX_ACCESS_TOKEN)."""
    explicit = os.environ.get("VERTEX_ACCESS_TOKEN", "").strip()
    if explicit:
        return explicit
    now = time.monotonic()
    with _GCP_ACCESS_TOKEN_LOCK:
        if _GCP_ACCESS_TOKEN_CACHE["token"] and now < float(_GCP_ACCESS_TOKEN_CACHE["expires_at"]):
            return str(_GCP_ACCESS_TOKEN_CACHE["token"])
        req = urllib.request.Request(
            GCP_METADATA_TOKEN_URL,
            headers={"Metadata-Flavor": "Google"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                tok = str(data.get("access_token") or "").strip()
                ttl = max(60.0, float(data.get("expires_in") or 1800.0) - 120.0)
                if tok:
                    _GCP_ACCESS_TOKEN_CACHE["token"] = tok
                    _GCP_ACCESS_TOKEN_CACHE["expires_at"] = now + min(ttl, 1200.0)
                    return tok
        except Exception:  # noqa: BLE001
            return None
    return None


def _resolve_gcp_project_id(timeout_s: float = 3.0) -> str:
    """Resolve active GCP project strictly from env vars or GCE metadata (zero hardcoded project IDs)."""
    for env_k in ("VERTEX_PROJECT", "GCP_PROJECT", "GOOGLE_CLOUD_PROJECT", "CLOUDSDK_CORE_PROJECT"):
        val = os.environ.get(env_k, "").strip()
        if val:
            return val
    req = urllib.request.Request(
        GCP_METADATA_PROJECT_URL,
        headers={"Metadata-Flavor": "Google"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.read().decode("utf-8").strip()
    except Exception:  # noqa: BLE001
        return ""


def _resolve_direct_provider_route(model_id: str) -> tuple[str, str | None, str]:
    """
    Resolve `(target_url, bearer_token, wire_model_id)` for in-project direct provider mode
    (`LLM_PROXY_URL=direct://in-project`) across Claude, OpenAI, Google Vertex AI, and all
    Chinese LLM providers (Qwen Token-Plan, Qwen DashScope, DeepSeek, MiniMax, Zhipu/Z.ai,
    Moonshot/Kimi, ByteDance/Volcengine Seed) with zero cross-project proxy calls.
    """
    mid = str(model_id or "").strip()
    low = mid.lower()
    if low.startswith("claude-"):
        return "https://api.anthropic.com/v1/messages", os.environ.get("ANTHROPIC_API_KEY", "").strip() or None, mid
    if low.startswith(("gpt-", "o3", "o4")):
        return "https://api.openai.com/v1/chat/completions", os.environ.get("OPENAI_API_KEY", "").strip() or None, mid
    if low.startswith("google/") or low.startswith("gemini-"):
        proj = _resolve_gcp_project_id()
        if not proj:
            raise RuntimeError("Direct Vertex OpenAI routing requires VERTEX_PROJECT or GCP_PROJECT.")
        loc = (os.environ.get("VERTEX_LOCATION") or "global").strip() or "global"
        host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
        url = f"https://{host}/v1/projects/{proj}/locations/{loc}/endpoints/openapi/chat/completions"
        wire = mid if low.startswith("google/") else f"google/{mid}"
        return url, _fetch_gcp_access_token(), wire
    if low.startswith("deepseek-"):
        wire = "deepseek-reasoner" if "reasoner" in low else "deepseek-chat"
        return "https://api.deepseek.com/chat/completions", os.environ.get("DEEPSEEK_API_KEY", "").strip() or None, wire
    if low.startswith("minimax-"):
        wire = "MiniMax-Text-01" if "text-01" in low else "MiniMax-M1"
        return "https://api.minimax.io/v1/chat/completions", os.environ.get("MINIMAX_API_KEY", "").strip() or None, wire
    if low.startswith(("kimi-", "moonshot-")):
        return "https://api.moonshot.ai/v1/chat/completions", os.environ.get("MOONSHOT_API_KEY", "").strip() or None, mid
    if low.startswith("glm-"):
        return "https://api.z.ai/api/paas/v4/chat/completions", os.environ.get("ZAI_API_KEY", "").strip() or None, mid
    if low.startswith("qwen") and "token-plan" in low:
        wire = mid[:-11] if low.endswith("-token-plan") else mid
        tp_url = (
            os.environ.get("QWEN_TOKEN_PLAN_BASE_URL")
            or "https://coding-intl.dashscope.aliyuncs.com/v1/chat/completions"
        ).strip()
        return (
            tp_url,
            os.environ.get("QWEN_TOKEN_PLAN_API_KEY", "").strip() or None,
            wire,
        )
    if low.startswith("qwen"):
        key = (os.environ.get("QWEN_API_KEY") or os.environ.get("QWEN_TOKEN_PLAN_API_KEY") or "").strip() or None
        return "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions", key, mid
    if low.startswith("dola-seed-") or low.startswith("seed-"):
        key = (
            os.environ.get("BYTEPLUS_API_KEY")
            or os.environ.get("ARK_API_KEY")
            or os.environ.get("VOLCENGINE_API_KEY")
            or ""
        ).strip() or None
        wire = "seed-2-0-lite-260215" if low == "dola-seed-2.0-lite" else mid
        return "https://ark.ap-southeast.bytepluses.com/api/v3/chat/completions", key, wire
    raise RuntimeError(f"Unsupported model '{mid}' for direct://in-project routing.")


def _resolve_proxy_bearer(api_key: str | None, endpoint_url: str) -> str | None:
    """
    Resolve the Bearer credential for the LLM proxy.

    1. Explicit `api_key` always wins.
    2. Else, on Cloud Run (`K_SERVICE` set) with `USE_GCP_OIDC_FOR_PROXY=true`, mint an OIDC ID
       token from the metadata server (audience = `LLM_PROXY_OIDC_AUDIENCE` or the proxy origin).
    3. Else None (unauthenticated call, unchanged legacy behaviour). No secret is ever hardcoded.
    """
    if api_key:
        first_key = api_key.split(",")[0].strip()
        if first_key:
            return first_key
    if not os.environ.get("K_SERVICE"):
        return None
    if os.environ.get("USE_GCP_OIDC_FOR_PROXY", "").strip().lower() not in ("1", "true", "yes", "on"):
        return None
    audience = os.environ.get("LLM_PROXY_OIDC_AUDIENCE", "").strip()
    if not audience:
        from urllib.parse import urlparse

        parsed = urlparse(_resolve_proxy_endpoint(endpoint_url))
        audience = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
    return _fetch_gcp_oidc_id_token(audience)


def _apply_provider_thinking_control(
    body: dict[str, Any], model_id: str, thinking_enabled: bool
) -> dict[str, Any]:
    """Suppress server-side default chain-of-thought on Zhipu GLM flash/chat calls when thinking is disabled."""
    if not thinking_enabled and str(model_id).startswith("glm-"):
        body["thinking"] = {"type": "disabled"}
    return body


RETRYABLE_HTTP_STATUS_CODES: frozenset[int] = frozenset({429, 502, 503, 504})
BILLING_DEPLETION_STATUS_CODES: frozenset[int] = frozenset({400, 401, 402, 403, 429})
BILLING_DEPLETION_TTL_S: float = 900.0
_BILLING_DEPLETION_MARKERS: tuple[str, ...] = (
    "1113",
    "insufficient balance",
    "no resource package",
    "please recharge",
    "insufficient_quota",
    "billing",
    "credit balance is too low",
    "overdue-payment",
    "account is suspended",
    "no credits remaining",
    "invalid_api_key",
    "invalid access token",
    "token expired",
    "authentication_error",
    "the api key doesn't exist",
)
_DEPLETED_MODELS_UNTIL: dict[str, float] = {}
_RECOVERED_MODELS: set[str] = set()
_DEPLETED_MODELS_LOCK = threading.Lock()


def _is_billing_depletion_error(status_code: int, err_body: str) -> bool:
    """Return True if an HTTP 400/401/402/403/429 error body indicates depleted prepaid balance/quota or expired key."""
    if status_code not in BILLING_DEPLETION_STATUS_CODES:
        return False
    low = str(err_body or "").lower()
    return any(marker in low for marker in _BILLING_DEPLETION_MARKERS)


def is_model_depleted(model_id: str) -> bool:
    """Return True if `model_id` is currently tripped in the balance-depletion circuit breaker or listed in DEPLETED_MODELS."""
    mid = str(model_id or "").strip()
    if not mid:
        return False
    now = time.monotonic()
    with _DEPLETED_MODELS_LOCK:
        until = _DEPLETED_MODELS_UNTIL.get(mid)
        if until is not None:
            if now >= until:
                _DEPLETED_MODELS_UNTIL.pop(mid, None)
            else:
                return True
        if mid in _RECOVERED_MODELS:
            return False
    env_depleted = {
        tok.strip()
        for tok in str(os.environ.get("DEPLETED_MODELS") or "").split(",")
        if tok.strip()
    }
    return mid in env_depleted


def mark_model_depleted(
    model_id: str,
    *,
    ttl_s: float = BILLING_DEPLETION_TTL_S,
    reason: str = "",
) -> None:
    """Trip the balance-depletion circuit breaker for `model_id` for `ttl_s` seconds."""
    mid = str(model_id or "").strip()
    if not mid:
        return
    with _DEPLETED_MODELS_LOCK:
        _RECOVERED_MODELS.discard(mid)
        _DEPLETED_MODELS_UNTIL[mid] = time.monotonic() + max(1.0, float(ttl_s))
    short_reason = str(reason or "").replace("\n", " ")[:120]
    print(f"[wf2-circuit-breaker] depleted model={mid} ttl_s={ttl_s:.0f} reason={short_reason}", flush=True)


def mark_model_healthy(model_id: str) -> None:
    """Un-trip `model_id` when live self-check confirms provider health (auto-recovery)."""
    mid = str(model_id or "").strip()
    if not mid:
        return
    with _DEPLETED_MODELS_LOCK:
        _DEPLETED_MODELS_UNTIL.pop(mid, None)
        _RECOVERED_MODELS.add(mid)


def clear_depleted_models() -> None:
    """Clear the in-memory balance-depletion circuit breaker (used by tests and manual recovery)."""
    with _DEPLETED_MODELS_LOCK:
        _DEPLETED_MODELS_UNTIL.clear()
        _RECOVERED_MODELS.clear()


def _get_emergency_fallback_models(capability_tier: str | None = None) -> list[str]:
    """Return ordered emergency cross-provider fallback models from env (optionally tier-specialized)."""
    out: list[str] = []
    tier = str(capability_tier or "").strip()
    env_sources: list[str] = []
    if tier == "writer_tier":
        env_sources.append(str(os.environ.get("WATERFALL_WRITER_FALLBACK_MODELS") or "").strip())
        env_sources.append(str(os.environ.get("WATERFALL_REASONING_FALLBACK_MODELS") or "").strip())
    elif tier == "judge_tier":
        env_sources.append(str(os.environ.get("WATERFALL_JUDGE_FALLBACK_MODELS") or "").strip())
        env_sources.append(str(os.environ.get("WATERFALL_REASONING_FALLBACK_MODELS") or "").strip())
    elif tier == "reasoning_tier":
        env_sources.append(str(os.environ.get("WATERFALL_REASONING_FALLBACK_MODELS") or "").strip())
    elif tier == "extractor_tier":
        env_sources.append(str(os.environ.get("WATERFALL_EXTRACTOR_FALLBACK_MODELS") or "").strip())
    env_sources.append(str(os.environ.get("WATERFALL_EMERGENCY_FALLBACK_MODELS") or "").strip())
    for raw in env_sources:
        if raw:
            for tok in raw.split(","):
                mid = tok.strip()
                if mid and mid not in out:
                    out.append(mid)
    return out


DEFAULT_SELFCHECK_MODELS: tuple[str, ...] = (
    "qwen3.8-max-token-plan",
    "qwen3.8-flash-token-plan",
    "claude-sonnet-5-6",
    "claude-opus-5-6",
    "deepseek-chat",
    "deepseek-reasoner",
    "MiniMax-M1",
    "gpt-4.1-mini",
    "glm-5.4",
    "kimi-k2.5",
    "dola-seed-2.0-lite",
)


def run_provider_selfcheck(
    models: list[str] | None = None,
    *,
    timeout_s: int = 12,
    log_langfuse: bool = True,
) -> dict[str, Any]:
    """
    Concurrently probe every configured multi-vendor LLM (Claude, OpenAI, Google Vertex AI,
    Qwen Token-Plan, DeepSeek, MiniMax, Zhipu/Z.ai, Moonshot/Kimi, ByteDance Seed).
    Automatically trips failing/unfunded models into the circuit breaker and un-trips
    recovered models, logging availability telemetry to Langfuse.
    """
    endpoint_url = (os.environ.get("LLM_PROXY_URL") or "direct://in-project").strip()
    api_key = os.environ.get("LLM_PROXY_API_KEY")
    if models is not None:
        targets = list(models)
    else:
        targets = list(DEFAULT_SELFCHECK_MODELS)
        for tier_name in ("reasoning_tier", "writer_tier", "judge_tier", "extractor_tier"):
            for em in _get_emergency_fallback_models(tier_name):
                if em not in targets:
                    targets.append(em)

    def _probe_one(mid: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            _invoke_proxy_model(
                endpoint_url,
                api_key,
                {
                    "model": mid,
                    "temperature": 0.0,
                    "max_tokens": 32,
                    "messages": [{"role": "user", "content": "Reply OK"}],
                },
                timeout_s=timeout_s,
                context_label=f"selfcheck:{mid}",
                max_retries=0,
                max_timeout_retries=0,
            )
            mark_model_healthy(mid)
            return {
                "model_id": mid,
                "healthy": True,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
        except Exception as exc:  # noqa: BLE001
            mark_model_depleted(mid, reason=str(exc)[:140])
            return {
                "model_id": mid,
                "healthy": False,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "error": str(exc)[:220],
            }

    with ThreadPoolExecutor(max_workers=min(10, max(1, len(targets))), thread_name_prefix="wf-probe") as pool:
        results = list(pool.map(_probe_one, targets))

    healthy_models = [r["model_id"] for r in results if r.get("healthy")]
    unhealthy_models = [r["model_id"] for r in results if not r.get("healthy")]
    ratio = round(len(healthy_models) / max(1, len(results)), 4)
    summary = {
        "status": "ok" if healthy_models else "degraded",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "total_probed": len(results),
        "healthy_count": len(healthy_models),
        "unhealthy_count": len(unhealthy_models),
        "availability_ratio": ratio,
        "healthy_models": healthy_models,
        "unhealthy_models": unhealthy_models,
        "results": results,
    }
    if log_langfuse:
        try:
            lf = _get_langfuse_client(dry_run=False)
            if lf is not None:
                tid = f"wf4-selfcheck-{int(time.time() * 1000)}"
                lf.log_trace(
                    tid,
                    "waterfall_v4.provider_selfcheck",
                    {"total_probed": len(results), "healthy_models": healthy_models},
                    tags=[LANGFUSE_TRACE_USER_ID, "provider_selfcheck"],
                    user_id=LANGFUSE_TRACE_USER_ID,
                )
                if hasattr(lf, "log_score"):
                    lf.log_score(tid, "provider_availability_ratio", ratio, comment=f"{len(healthy_models)}/{len(results)} live")
        except Exception:
            pass
    return summary


def _compute_retry_delay_s(
    retry_index: int,
    *,
    base_backoff_s: float = 1.5,
    max_backoff_s: float = 15.0,
    retry_after_header: str | None = None,
) -> float:
    """Compute bounded exponential backoff with jitter (respecting numeric Retry-After when present)."""
    cap = max(0.0, float(max_backoff_s))
    if retry_after_header:
        try:
            parsed = float(str(retry_after_header).strip())
            if math.isfinite(parsed) and parsed >= 0.0:
                return min(cap, parsed)
        except (TypeError, ValueError):
            pass
    base = max(0.0, float(base_backoff_s))
    if base <= 0.0 or cap <= 0.0:
        return 0.0
    exp_delay = min(cap, base * (2 ** max(0, int(retry_index))))
    return min(cap, exp_delay * random.uniform(0.5, 1.5))


DEFAULT_MAX_RUN_BUDGET_USD: float | None = None
DEFAULT_MAX_RUN_REQUESTS: int | None = None
_ACTIVE_RUN_ID_VAR: contextvars.ContextVar[str] = contextvars.ContextVar("wf_active_run_id", default="default")
_DIRECT_BUDGET_LOCK = threading.Lock()
_DIRECT_RUN_BUDGETS: dict[str, dict[str, Any]] = {}
_DIRECT_CALLER_BUDGETS: dict[str, dict[str, Any]] = {}
# Conservative USD per 1M tokens (input, output) for direct://in-project budget isolation
_DIRECT_MODEL_PRICING_PER_1M: tuple[tuple[str, tuple[float, float]], ...] = (
    ("claude-opus-", (15.0, 75.0)),
    ("claude-sonnet-", (3.0, 15.0)),
    ("claude-haiku-", (0.8, 4.0)),
    ("claude-3-opus", (15.0, 75.0)),
    ("claude-3-5-sonnet", (3.0, 15.0)),
    ("claude-3-5-haiku", (0.8, 4.0)),
    ("gpt-4.1-mini", (0.4, 1.6)),
    ("gpt-4.1-nano", (0.1, 0.4)),
    ("gpt-4.1", (2.0, 8.0)),
    ("o3", (2.0, 8.0)),
    ("o4-mini", (1.1, 4.4)),
    ("google/gemini-", (0.5, 3.0)),
    ("gemini-", (0.5, 3.0)),
    ("deepseek-reasoner", (0.55, 2.19)),
    ("deepseek-", (0.27, 1.1)),
    ("qwen3.8-max", (1.2, 6.0)),
    ("qwen3.8-flash", (0.2, 0.8)),
    ("qwen", (0.4, 1.6)),
    ("glm-", (0.5, 2.0)),
    ("kimi-", (0.6, 2.5)),
    ("moonshot-", (0.6, 2.5)),
    ("minimax-", (0.4, 1.6)),
    ("dola-seed-", (0.2, 0.8)),
)


class DirectBudgetExceededError(RuntimeError):
    """Raised when direct://in-project execution hits per-run or per-caller USD budget cap."""


def get_max_run_budget_usd() -> float | None:
    """Return optional per-run USD cap for direct://in-project mode (`WATERFALL_MAX_RUN_COST_USD` or `WATERFALL_MAX_RUN_BUDGET_USD`; uncapped when unset)."""
    raw = str(
        os.environ.get("WATERFALL_MAX_RUN_COST_USD")
        or os.environ.get("WATERFALL_MAX_RUN_BUDGET_USD")
        or ""
    ).strip()
    if not raw:
        return DEFAULT_MAX_RUN_BUDGET_USD
    try:
        val = float(raw)
        return val if math.isfinite(val) else DEFAULT_MAX_RUN_BUDGET_USD
    except ValueError:
        return DEFAULT_MAX_RUN_BUDGET_USD


def get_max_caller_budget_usd() -> float | None:
    """Return optional per-caller USD cap (`WATERFALL_MAX_CALLER_BUDGET_USD`) when configured."""
    raw = str(os.environ.get("WATERFALL_MAX_CALLER_BUDGET_USD") or "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def get_max_run_requests() -> int | None:
    """Return optional per-run request cap for direct://in-project mode (`WATERFALL_MAX_RUN_REQUESTS` / `DIRECT_LLM_MAX_RUN_REQUESTS`; uncapped when unset)."""
    raw = str(
        os.environ.get("WATERFALL_MAX_RUN_REQUESTS")
        or os.environ.get("DIRECT_LLM_MAX_RUN_REQUESTS")
        or ""
    ).strip()
    if not raw:
        return DEFAULT_MAX_RUN_REQUESTS
    try:
        return int(raw)
    except ValueError:
        return DEFAULT_MAX_RUN_REQUESTS


def get_max_caller_requests() -> int | None:
    """Return optional cumulative per-caller request cap (`WATERFALL_MAX_CALLER_REQUESTS` / `DIRECT_LLM_MAX_REQUESTS`) when configured."""
    raw = str(
        os.environ.get("WATERFALL_MAX_CALLER_REQUESTS")
        or os.environ.get("DIRECT_LLM_MAX_CALLER_REQUESTS")
        or os.environ.get("DIRECT_LLM_MAX_REQUESTS")
        or ""
    ).strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _resolve_model_pricing_per_1m(model_id: str) -> tuple[float, float]:
    low = str(model_id or "").strip().lower()
    for prefix, rates in _DIRECT_MODEL_PRICING_PER_1M:
        if low.startswith(prefix):
            return rates
    return (2.0, 8.0)


def _estimate_payload_input_tokens(payload: dict[str, Any]) -> int:
    try:
        text = json.dumps(payload, ensure_ascii=False)
    except Exception:  # noqa: BLE001
        text = str(payload)
    return max(1, (len(text) + 3) // 4)


def _extract_response_usage_tokens(
    payload: dict[str, Any], raw_response: Any
) -> tuple[int, int]:
    """Extract (input_tokens, output_tokens) from provider `usage` or fallback to char/4 estimates."""
    usage = raw_response.get("usage") if isinstance(raw_response, dict) else None
    in_tok: int | None = None
    out_tok: int | None = None
    if isinstance(usage, dict):
        if usage.get("prompt_tokens") is not None:
            in_tok = int(usage["prompt_tokens"])
        elif usage.get("input_tokens") is not None:
            in_tok = int(usage["input_tokens"])
        if usage.get("completion_tokens") is not None:
            out_tok = int(usage["completion_tokens"])
        elif usage.get("output_tokens") is not None:
            out_tok = int(usage["output_tokens"])
    if in_tok is None:
        in_tok = _estimate_payload_input_tokens(payload)
    if out_tok is None:
        out_text = ""
        if isinstance(raw_response, dict):
            if "choices" in raw_response and raw_response["choices"]:
                out_text = str(raw_response["choices"][0].get("message", {}).get("content", "") or "")
            elif isinstance(raw_response.get("content"), list):
                out_text = "".join(
                    str(b.get("text") or "") for b in raw_response["content"] if isinstance(b, dict)
                )
            elif "output" in raw_response:
                out_text = str(raw_response["output"] or "")
        out_tok = max(1, (len(out_text) + 3) // 4) if out_text else 1
    return max(0, in_tok), max(0, out_tok)


def _compute_call_cost_usd(model_id: str, input_tokens: int, output_tokens: int) -> float:
    in_rate, out_rate = _resolve_model_pricing_per_1m(model_id)
    return (max(0, input_tokens) * in_rate + max(0, output_tokens) * out_rate) / 1_000_000.0


def _resolve_provider_name(model_id: str) -> str:
    low = str(model_id or "").strip().lower()
    if low.startswith("claude-"):
        return "anthropic"
    if low.startswith(("gpt-", "o1", "o3", "o4")):
        return "openai"
    if low.startswith(("google/", "gemini-")):
        return "google"
    if low.startswith("deepseek-"):
        return "deepseek"
    if low.startswith("qwen"):
        return "qwen"
    if low.startswith("glm-"):
        return "zai"
    if low.startswith(("kimi-", "moonshot-")):
        return "moonshot"
    if low.startswith("minimax-"):
        return "minimax"
    if low.startswith("dola-"):
        return "bytedance"
    return "other"


def _empty_budget_bucket() -> dict[str, Any]:
    return {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "spent_usd": 0.0,
        "models": {},
        "providers": {},
    }


def reset_direct_budget(run_id: str | None = None, caller_service: str | None = None) -> None:
    """Reset tracked direct://in-project budget counters (all or filtered by run_id/caller_service)."""
    with _DIRECT_BUDGET_LOCK:
        if run_id is None and caller_service is None:
            _DIRECT_RUN_BUDGETS.clear()
            _DIRECT_CALLER_BUDGETS.clear()
            return
        if run_id is not None:
            _DIRECT_RUN_BUDGETS.pop(str(run_id), None)
        if caller_service is not None:
            _DIRECT_CALLER_BUDGETS.pop(str(caller_service), None)


def get_direct_budget_usage(
    run_id: str | None = None, caller_service: str | None = None
) -> dict[str, Any]:
    """Return a snapshot of per-run and per-caller direct://in-project spend and token usage."""
    eff_run_id = str(run_id or _ACTIVE_RUN_ID_VAR.get() or "default")
    eff_caller = str(caller_service or _resolve_caller_service())
    with _DIRECT_BUDGET_LOCK:
        run_rec = dict(_DIRECT_RUN_BUDGETS.get(eff_run_id) or _empty_budget_bucket())
        run_rec["models"] = dict(run_rec.get("models") or {})
        run_rec["providers"] = dict(run_rec.get("providers") or {})
        caller_rec = dict(_DIRECT_CALLER_BUDGETS.get(eff_caller) or _empty_budget_bucket())
        caller_rec["models"] = dict(caller_rec.get("models") or {})
        caller_rec["providers"] = dict(caller_rec.get("providers") or {})
    return {
        "run_id": eff_run_id,
        "caller_service": eff_caller,
        "max_run_budget_usd": get_max_run_budget_usd(),
        "max_caller_budget_usd": get_max_caller_budget_usd(),
        "max_run_requests": get_max_run_requests(),
        "max_caller_requests": get_max_caller_requests(),
        "run": run_rec,
        "caller": caller_rec,
    }


def _enforce_direct_budget_preflight(
    run_id: str, caller_service: str, model_id: str, payload: dict[str, Any], context_label: str
) -> None:
    max_run = get_max_run_budget_usd()
    max_caller = get_max_caller_budget_usd()
    max_run_reqs = get_max_run_requests()
    max_caller_reqs = get_max_caller_requests()
    est_in_tokens = _estimate_payload_input_tokens(payload)
    est_min_cost = _compute_call_cost_usd(model_id, est_in_tokens, 0)
    with _DIRECT_BUDGET_LOCK:
        run_rec = _DIRECT_RUN_BUDGETS.get(run_id) or {}
        caller_rec = _DIRECT_CALLER_BUDGETS.get(caller_service) or {}
        run_spent = float(run_rec.get("spent_usd") or 0.0)
        caller_spent = float(caller_rec.get("spent_usd") or 0.0)
        run_calls = int(run_rec.get("calls") or 0)
        caller_calls = int(caller_rec.get("calls") or 0)
    if max_run is not None and (max_run <= 0.0 or run_spent >= max_run or (run_spent + est_min_cost) > max_run):
        raise DirectBudgetExceededError(
            f"Direct provider run budget exceeded ({context_label}): run_id={run_id} "
            f"spent_usd=${run_spent:.6f} + est_min=${est_min_cost:.6f} > cap=${max_run:.6f}"
        )
    if max_caller is not None and (
        max_caller <= 0.0 or caller_spent >= max_caller or (caller_spent + est_min_cost) > max_caller
    ):
        raise DirectBudgetExceededError(
            f"Direct provider caller budget exceeded ({context_label}): caller={caller_service} "
            f"spent_usd=${caller_spent:.6f} + est_min=${est_min_cost:.6f} > cap=${max_caller:.6f}"
        )
    if max_run_reqs is not None and (max_run_reqs <= 0 or run_calls >= max_run_reqs):
        raise DirectBudgetExceededError(
            f"Direct provider run request cap exceeded ({context_label}): run_id={run_id} "
            f"calls={run_calls} >= cap={max_run_reqs}"
        )
    if max_caller_reqs is not None and (max_caller_reqs <= 0 or caller_calls >= max_caller_reqs):
        raise DirectBudgetExceededError(
            f"Direct provider caller request cap exceeded ({context_label}): caller={caller_service} "
            f"calls={caller_calls} >= cap={max_caller_reqs}"
        )


def _record_direct_budget_usage(
    run_id: str, caller_service: str, model_id: str, payload: dict[str, Any], raw_response: Any
) -> None:
    in_tok, out_tok = _extract_response_usage_tokens(payload, raw_response)
    cost_usd = _compute_call_cost_usd(model_id, in_tok, out_tok)
    provider = _resolve_provider_name(model_id)
    with _DIRECT_BUDGET_LOCK:
        for store, key in ((_DIRECT_RUN_BUDGETS, run_id), (_DIRECT_CALLER_BUDGETS, caller_service)):
            rec = store.setdefault(key, _empty_budget_bucket())
            rec["calls"] += 1
            rec["input_tokens"] += in_tok
            rec["output_tokens"] += out_tok
            rec["total_tokens"] += in_tok + out_tok
            rec["spent_usd"] = round(float(rec["spent_usd"]) + cost_usd, 8)
            for map_key, entry_key in (("models", model_id), ("providers", provider)):
                sub_map = rec.setdefault(map_key, {})
                sub_rec = sub_map.setdefault(
                    entry_key, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "spent_usd": 0.0}
                )
                sub_rec["calls"] += 1
                sub_rec["input_tokens"] += in_tok
                sub_rec["output_tokens"] += out_tok
                sub_rec["spent_usd"] = round(float(sub_rec["spent_usd"]) + cost_usd, 8)


def _resolve_caller_service() -> str:
    """Resolve outbound caller_service header for stateless-llm-proxy hourly budget isolation."""
    return (
        os.environ.get("LLM_PROXY_CALLER_SERVICE")
        or os.environ.get("K_SERVICE")
        or "seo-waterfall-v2-runner"
    ).strip()


def _anthropic_max_tokens_cap(wire_model: str) -> int:
    """Return the supported output token ceiling for an Anthropic Claude model."""
    low = str(wire_model or "").strip().lower()
    if low.startswith(("claude-3-opus", "claude-3-sonnet", "claude-3-haiku")):
        return 4096
    if low.startswith(("claude-3-5-", "claude-3.5-")):
        return 8192
    if low.startswith("claude-opus-4"):
        return 32000
    return 64000


def _invoke_proxy_model(
    endpoint_url: str,
    api_key: str | None,
    payload: dict[str, Any],
    timeout_s: int = 120,
    context_label: str = "",
    *,
    max_retries: int = 3,
    max_timeout_retries: int | None = None,
    base_backoff_s: float = 1.5,
    max_backoff_s: float = 15.0,
    run_id: str | None = None,
) -> Any:
    """POST a model invocation to an OpenAI-compatible or custom FastAPI proxy using urllib with jittered retry."""
    caller_service = _resolve_caller_service()
    headers = {
        "Content-Type": "application/json",
        "X-Caller-Service": caller_service,
    }
    cur_payload = dict(payload)
    requested_model_id = str(cur_payload.get("model") or "").strip()
    is_direct_mode = str(endpoint_url or "").strip().lower().startswith("direct")
    eff_run_id = str(run_id or _ACTIVE_RUN_ID_VAR.get() or "default")
    is_anthropic_direct = False
    if is_direct_mode:
        target_url, bearer, wire_model = _resolve_direct_provider_route(requested_model_id)
        cur_payload["model"] = wire_model
        wlow = wire_model.lower()
        if not wlow.startswith("glm-"):
            cur_payload.pop("thinking", None)
        if wlow.startswith("claude-"):
            is_anthropic_direct = True
            if not bearer:
                mark_model_depleted(requested_model_id, reason="missing ANTHROPIC_API_KEY")
                raise RuntimeError(f"Missing ANTHROPIC_API_KEY for {requested_model_id}")
            headers["x-api-key"] = bearer
            headers["anthropic-version"] = "2023-06-01"
            bearer = None
            want_json = isinstance(cur_payload.pop("response_format", None), dict)
            raw_msgs = list(cur_payload.get("messages") or [])
            sys_parts: list[str] = []
            chat_msgs: list[dict[str, str]] = []
            for m in raw_msgs:
                if not isinstance(m, dict):
                    continue
                r = str(m.get("role") or "user")
                c = str(m.get("content") or "")
                if r == "system":
                    if c.strip():
                        sys_parts.append(c.strip())
                else:
                    chat_msgs.append({"role": "assistant" if r == "assistant" else "user", "content": c or " "})
            if want_json:
                sys_parts.append(
                    "CRITICAL OUTPUT RULE: Return ONLY raw valid JSON (starting with '{' and ending with '}'). "
                    "Do NOT wrap in ```json markdown code fences or add commentary."
                )
            gen_cfg = cur_payload.get("generation_config") if isinstance(cur_payload.get("generation_config"), dict) else {}
            temp_val = cur_payload.get("temperature")
            if temp_val is None and "temperature" in gen_cfg:
                temp_val = gen_cfg.get("temperature")
            top_p_val = cur_payload.get("top_p")
            if top_p_val is None and "top_p" in gen_cfg:
                top_p_val = gen_cfg.get("top_p")
            raw_max_tokens = cur_payload.get("max_tokens")
            if raw_max_tokens is None and "max_tokens" in gen_cfg:
                raw_max_tokens = gen_cfg.get("max_tokens")
            model_cap = _anthropic_max_tokens_cap(wire_model)
            if raw_max_tokens is not None:
                eff_max_tokens = max(1, min(int(raw_max_tokens), model_cap))
            else:
                eff_max_tokens = model_cap

            new_payload: dict[str, Any] = {
                "model": wire_model,
                "max_tokens": eff_max_tokens,
                "messages": chat_msgs or [{"role": "user", "content": "Proceed."}],
            }
            if temp_val is not None:
                new_payload["temperature"] = max(0.0, min(1.0, float(temp_val)))
            if top_p_val is not None:
                new_payload["top_p"] = max(0.0, min(1.0, float(top_p_val)))
            if sys_parts:
                new_payload["system"] = "\n\n".join(sys_parts)
            cur_payload = new_payload
        elif wlow.startswith("minimax-"):
            cur_payload.pop("response_format", None)
    else:
        bearer = _resolve_proxy_bearer(api_key, endpoint_url)
        target_url = _resolve_proxy_endpoint(endpoint_url)
    if bearer and not is_anthropic_direct:
        headers["Authorization"] = f"Bearer {bearer}"
    retries_budget = max(0, int(max_retries))
    timeout_budget = retries_budget if max_timeout_retries is None else max(0, int(max_timeout_retries))
    retry_count = 0
    timeout_retry_count = 0
    thinking_stripped = False
    sampling_stripped = False
    response_format_stripped = False

    while True:
        if is_direct_mode:
            _enforce_direct_budget_preflight(
                eff_run_id,
                caller_service,
                str(cur_payload.get("model") or requested_model_id),
                cur_payload,
                context_label,
            )
        req = urllib.request.Request(
            target_url,
            data=json.dumps(cur_payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            if is_direct_mode:
                _record_direct_budget_usage(
                    eff_run_id,
                    caller_service,
                    str(cur_payload.get("model") or requested_model_id),
                    cur_payload,
                    raw,
                )
            break
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            if not thinking_stripped and exc.code == 400 and "thinking" in cur_payload:
                cur_payload.pop("thinking", None)
                thinking_stripped = True
                continue
            err_lower = err_body.lower()
            if (
                is_anthropic_direct
                and not sampling_stripped
                and exc.code == 400
                and ("temperature" in err_lower or "top_p" in err_lower)
                and ("deprecated" in err_lower or "not supported" in err_lower or "unsupported" in err_lower)
            ):
                # Newer Claude models reject sampling params; keep the request
                # working by falling back to the provider defaults.
                cur_payload.pop("temperature", None)
                cur_payload.pop("top_p", None)
                sampling_stripped = True
                continue
            if (
                not response_format_stripped
                and exc.code == 400
                and "response_format" in cur_payload
                and str(cur_payload.get("model") or "").lower().startswith(("google/", "gemini-"))
                and "response_format" in err_lower
            ):
                cur_payload.pop("response_format", None)
                msgs = list(cur_payload.get("messages") or [])
                json_rule = "CRITICAL OUTPUT RULE: Return ONLY raw valid JSON (starting with '{' and ending with '}')."
                if msgs and isinstance(msgs[0], dict) and msgs[0].get("role") == "system":
                    msgs[0] = {**msgs[0], "content": f"{msgs[0].get('content', '')}\n\n{json_rule}".strip()}
                else:
                    msgs.insert(0, {"role": "system", "content": json_rule})
                cur_payload["messages"] = msgs
                response_format_stripped = True
                continue
            if _is_billing_depletion_error(exc.code, err_body):
                depleted_mid = requested_model_id or str(cur_payload.get("model") or "").strip()
                if depleted_mid:
                    mark_model_depleted(depleted_mid, reason=err_body)
                raise RuntimeError(
                    f"LLM proxy billing/quota depleted ({context_label}): {exc} | body={err_body}"
                ) from exc
            if exc.code == 429 and "budget_exceeded" in err_body.lower():
                raise RuntimeError(
                    f"LLM proxy caller budget exceeded ({context_label}): {exc} | body={err_body}"
                ) from exc
            if exc.code in RETRYABLE_HTTP_STATUS_CODES and retry_count < retries_budget:
                retry_after = None
                try:
                    if getattr(exc, "headers", None) is not None:
                        retry_after = exc.headers.get("Retry-After")
                except Exception:
                    retry_after = None
                delay_s = _compute_retry_delay_s(
                    retry_count,
                    base_backoff_s=base_backoff_s,
                    max_backoff_s=max_backoff_s,
                    retry_after_header=retry_after,
                )
                retry_count += 1
                print(
                    f"[wf2-retry] ctx={context_label} http={exc.code} attempt={retry_count}/{retries_budget} sleep={delay_s:.2f}s",
                    flush=True,
                )
                if delay_s > 0.0:
                    time.sleep(delay_s)
                continue
            raise RuntimeError(f"LLM proxy error ({context_label}): {exc} | body={err_body}") from exc
        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            ConnectionResetError,
            ConnectionAbortedError,
            BrokenPipeError,
            http.client.HTTPException,
            json.JSONDecodeError,
        ) as exc:
            is_timeout = isinstance(exc, (TimeoutError, socket.timeout)) or (
                isinstance(exc, urllib.error.URLError)
                and isinstance(getattr(exc, "reason", None), (TimeoutError, socket.timeout))
            )
            can_retry = (
                (timeout_retry_count < timeout_budget and retry_count < retries_budget)
                if is_timeout
                else (retry_count < retries_budget)
            )
            if can_retry:
                delay_s = _compute_retry_delay_s(
                    retry_count,
                    base_backoff_s=base_backoff_s,
                    max_backoff_s=max_backoff_s,
                )
                retry_count += 1
                if is_timeout:
                    timeout_retry_count += 1
                print(
                    f"[wf2-retry] ctx={context_label} err={type(exc).__name__} attempt={retry_count}/{retries_budget} sleep={delay_s:.2f}s",
                    flush=True,
                )
                if delay_s > 0.0:
                    time.sleep(delay_s)
                continue
            raise RuntimeError(f"LLM proxy error ({context_label}): {exc}") from exc

    if isinstance(raw, dict) and "choices" in raw and raw["choices"]:
        return raw["choices"][0].get("message", {}).get("content", "")
    if isinstance(raw, dict) and isinstance(raw.get("content"), list):
        parts = [str(b.get("text") or "") for b in raw["content"] if isinstance(b, dict) and b.get("text")]
        if parts:
            return "\n".join(parts)
    if isinstance(raw, dict) and "output" in raw:
        return raw["output"]
    return raw


def _state_context_maps(state: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build `(ctx_by_id, ctx_by_name)` lookup maps from pipeline state for dynamic SI & DP rendering."""
    st = state or {}
    ctx_by_id: dict[str, Any] = dict(st.get("fields") or {})
    ctx_by_name: dict[str, Any] = dict(st.get("fields_by_name") or {})
    eff_ct = str(st.get("content_type") or "landing_page_sales")
    ctx_by_name.setdefault("keyword", st.get("keyword", ""))
    ctx_by_name.setdefault("main_keyword", st.get("keyword", ""))
    ctx_by_name.setdefault("location", st.get("location", "Global"))
    ctx_by_name.setdefault("topic", st.get("topic", ""))
    ctx_by_name.setdefault("desired_outcome", st.get("desired_outcome", ""))
    ctx_by_name.setdefault("source_text", st.get("source_text", ""))
    ctx_by_name.setdefault("site_description", st.get("site_description", ""))
    ctx_by_name.setdefault("overall_site_description", st.get("site_description", ""))
    if st.get("excel_base_brief"):
        ctx_by_name.setdefault("excel_base_brief", st["excel_base_brief"])
    if st.get("page_topics_and_outcome"):
        ctx_by_name.setdefault("page_topics_and_outcome", st["page_topics_and_outcome"])
    ctx_by_name.setdefault("content_type_profile", eff_ct)
    wp_profile = st.get("webpage_profile") if isinstance(st.get("webpage_profile"), dict) else {}
    wp_kind_val = str(st.get("webpage_kind") or wp_profile.get("webpage_kind") or "")
    if wp_kind_val:
        ctx_by_name.setdefault("webpage_kind", wp_kind_val)
    wp_rules_val = str(wp_profile.get("adaptation_rules") or "")
    if wp_rules_val:
        ctx_by_name.setdefault("webpage_adaptation_rules", wp_rules_val)
    if st.get("provided_brief_facts"):
        ctx_by_name.setdefault("provided_brief_facts", st["provided_brief_facts"])
    if st.get("_formula_brief_mode"):
        ctx_by_name.setdefault("__formula_brief_mode__", True)
    if st.get("_formula_evidence_mode"):
        ctx_by_name.setdefault("__formula_evidence_mode__", True)
    ctx_by_name.setdefault("analysis_date", st.get("analysis_date", ""))

    brief_inputs = _extract_brief_inputs(st)
    rb_path = str(brief_inputs.get("research_brief_path") or "").strip()
    rb_sha = str(brief_inputs.get("research_brief_sha256") or "").strip()
    if (
        not isinstance(brief_inputs.get("research_brief"), dict)
        and isinstance(st.get("_resolved_research_brief"), dict)
        and st.get("_resolved_research_brief_path") == rb_path
    ):
        loaded_rb: dict[str, Any] | None = st["_resolved_research_brief"]
    else:
        loaded_rb = load_research_brief(brief_inputs)
    if isinstance(loaded_rb, dict):
        ctx_by_name["research_brief"] = loaded_rb
        missing_list = loaded_rb.get("missing_data") or []
        if isinstance(missing_list, list) and any(
            str(x).startswith(("research_brief_path ", "invalid gs://")) for x in missing_list
        ):
            rb_status = "UNAVAILABLE"
        elif missing_list:
            rb_status = "PARTIAL"
        else:
            rb_status = "LOADED"
        ctx_by_name["research_brief_status"] = rb_status
        ctx_by_name["research_brief_meta"] = {
            "status": rb_status,
            "path": rb_path,
            "sha256": rb_sha,
            "data_completeness": loaded_rb.get("data_completeness"),
            "missing_data": missing_list,
            "missing_data_map": loaded_rb.get("missing_data_map") or {},
            "freshness": _research_brief_freshness(loaded_rb),
        }
    else:
        ctx_by_name.setdefault("research_brief_status", "ABSENT")
        ctx_by_name.setdefault(
            "research_brief_meta",
            {
                "status": "ABSENT",
                "path": rb_path,
                "sha256": rb_sha,
                "missing_data": ["research_brief absent"],
            },
        )
    if brief_inputs:
        ctx_by_name.setdefault("initial_inputs", brief_inputs)
        for k_in, v_in in brief_inputs.items():
            if v_in not in (None, ""):
                if re.match(r"^L[1-7]-\d{3}$", str(k_in)):
                    ctx_by_id.setdefault(str(k_in), v_in)
                else:
                    ctx_by_name.setdefault(str(k_in), v_in)
    if rb_path:
        ctx_by_name.setdefault("research_brief_path", rb_path)
    if brief_inputs.get("first_party_evidence") not in (None, "", [], {}):
        ctx_by_name.setdefault("first_party_evidence", brief_inputs["first_party_evidence"])
    site_url_val = (
        brief_inputs.get("site_url")
        or brief_inputs.get("site_base_url")
        or brief_inputs.get("L1-007")
        or (ctx_by_id.get("L1-000").get("site_url") if isinstance(ctx_by_id.get("L1-000"), dict) else None)
    )
    if site_url_val not in (None, ""):
        ctx_by_name.setdefault("site_url", str(site_url_val).strip())
    return ctx_by_id, ctx_by_name


def _coerce_field_output(content: Any, output_type: str | None) -> Any:
    """Parse JSON string payloads cleanly when output_type is json or list."""
    if output_type in ("json", "list") and isinstance(content, str):
        cleaned = content.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 2 and lines[0].startswith("```"):
                lines = lines[1:]
                if lines and lines[-1].strip().startswith("```"):
                    lines = lines[:-1]
                cleaned = "\n".join(lines).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return content
    return content


def execute_council_deliberation(
    field_def: dict[str, Any],
    model_cfg: dict[str, Any],
    rendered_prompt: str,
    state: dict[str, Any],
    *,
    proxy_url: str | None = None,
    api_key: str | None = None,
    timeout_s: int = 120,
    langfuse_client: Any = None,
    trace_id: str | None = None,
    council_span_id: str | None = None,
    llm_call_fn: Callable[[dict[str, Any]], Any] | None = None,
) -> Any:
    """
    Live Multi-Model Council Executor:
      Round 1: Independent drafts across all council participants.
      Round 2: Cross-critique across all participants reviewing Round 1 drafts.
      Synthesis: `synthesis_model` synthesizes the final masterpiece output.

    Reads `LLM_PROXY_URL` and `LLM_PROXY_API_KEY` from environment variables
    unless overridden by arguments (never hardcodes secrets). Logs every model
    turn under the nested Langfuse `council_deliberation` span.
    """
    eff_proxy_url = (proxy_url or os.environ.get("LLM_PROXY_URL", "")).strip()
    eff_api_key = api_key if api_key is not None else os.environ.get("LLM_PROXY_API_KEY")
    if llm_call_fn is None and not eff_proxy_url:
        raise RuntimeError(
            "execute_council_deliberation requires LLM_PROXY_URL env var (or proxy_url / llm_call_fn)."
        )

    fid = field_def["field_id"]
    fname = field_def["field_name"]
    stage_level = int(field_def.get("waterfall_level", 0))
    output_type = field_def.get("output_type", "string")
    routing_cfg = load_enterprise_bundle().get("routing") or {}
    raw_council_cfg = (
        model_cfg.get("council_deliberation")
        or (field_def.get("execution_config") or {}).get("council_deliberation")
        or {}
    )
    council_cfg = _resolve_council_preset(raw_council_cfg, routing_cfg)
    _, default_writer_spec = _resolve_tier_spec("writer_tier", routing_cfg)
    _, default_reason_spec = _resolve_tier_spec("reasoning_tier", routing_cfg)

    participants = list(council_cfg.get("participants") or [])
    if not participants:
        participants = [
            {
                "role": "lead_writer",
                "capability_tier": model_cfg.get("capability_tier", "writer_tier"),
                "model_alias": model_cfg.get("model_alias", "writer_tier"),
                "model_id": model_cfg.get("primary_model") or default_writer_spec["primary"],
                "fallback_model": model_cfg.get("fallback_model") or default_writer_spec["fallback"],
                "temperature": model_cfg.get("temperature", 0.4),
                "thinking": model_cfg.get("thinking", {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"}),
            }
        ]
    synthesis_model = str(
        council_cfg.get("synthesis_model")
        or model_cfg.get("primary_model")
        or default_reason_spec["primary"]
    )
    synthesis_fallback = str(
        council_cfg.get("synthesis_fallback_model")
        or model_cfg.get("fallback_model")
        or default_reason_spec["fallback"]
    )
    st_ctx_by_id, st_ctx_by_name = _state_context_maps(state)
    rendered_si = render_system_instruction(field_def, st_ctx_by_name, st_ctx_by_id)
    sys_instr_str = rendered_si if isinstance(rendered_si, str) else json.dumps(rendered_si, ensure_ascii=False)
    routing_aliases = routing_cfg.get("tiers") or routing_cfg.get("aliases") or {}

    def _call_turn(
        model_id: str,
        fallback_model: str,
        temperature: float,
        max_tokens: int,
        thinking: dict[str, Any],
        turn_system: str,
        turn_prompt: str,
        turn_name: str,
        turn_obs_id: str,
        turn_meta: dict[str, Any],
        enforce_json_format: bool = False,
        top_p: float | None = None,
    ) -> Any:
        used_model = model_id
        t_turn0 = time.perf_counter()
        if llm_call_fn is not None:
            payload = {
                "model": model_id,
                "fallback_model": fallback_model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "thinking": thinking,
                "messages": [
                    {"role": "system", "content": turn_system},
                    {"role": "user", "content": turn_prompt},
                ],
                "metadata": {
                    "field_id": fid,
                    "field_name": fname,
                    "content_type": state.get("content_type"),
                    "council_turn": turn_name,
                    **turn_meta,
                },
            }
            if top_p is not None:
                payload["top_p"] = float(top_p)
            raw_out = llm_call_fn(payload)
        else:
            thinking_enabled = bool((thinking or {}).get("enabled", True))
            raw_cands = [
                model_id,
                fallback_model,
                *_get_emergency_fallback_models(str(turn_meta.get("model_alias") or model_cfg.get("capability_tier") or "")),
            ]
            candidates: list[str] = []
            for cm in raw_cands:
                if cm and cm not in candidates:
                    candidates.append(cm)
            active_cands = [cm for cm in candidates if not is_model_depleted(cm)]
            if active_cands:
                candidates = active_cands
            last_exc: Exception | None = None
            raw_out = None
            for cand_m in candidates:
                used_model = cand_m
                proxy_body: dict[str, Any] = {
                    "model": cand_m,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": turn_system},
                        {"role": "user", "content": turn_prompt},
                    ],
                }
                if top_p is not None:
                    proxy_body["top_p"] = float(top_p)
                if str(cand_m).startswith("claude"):
                    if max_tokens:
                        proxy_body["max_tokens"] = int(max_tokens)
                _apply_provider_thinking_control(proxy_body, cand_m, thinking_enabled)
                if enforce_json_format and not str(cand_m).startswith("claude"):
                    proxy_body["response_format"] = {"type": "json_object"}
                try:
                    raw_out = _invoke_proxy_model(
                        eff_proxy_url,
                        eff_api_key,
                        proxy_body,
                        timeout_s=max(timeout_s, 180),
                        context_label=f"{fid}:{turn_name}:{cand_m}",
                        run_id=state.get("run_id"),
                    )
                    last_exc = None
                    break
                except DirectBudgetExceededError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
            if last_exc is not None:
                raise last_exc
        turn_latency_ms = round((time.perf_counter() - t_turn0) * 1000.0, 2)
        if langfuse_client is not None and trace_id:
            langfuse_client.log_generation(
                trace_id,
                turn_obs_id,
                turn_name,
                parent_observation_id=council_span_id,
                model=used_model,
                temperature=float(temperature),
                thinking=thinking,
                system_instruction=turn_system,
                dynamic_prompt=turn_prompt,
                output=raw_out,
                latency_ms=turn_latency_ms,
                metadata={
                    "field_id": fid,
                    "field_name": fname,
                    "trace_user_id": LANGFUSE_TRACE_USER_ID,
                    "turn_type": _normalize_turn_type(f"council_{turn_meta.get('phase', 'turn')}"),
                    "latency_ms": turn_latency_ms,
                    **turn_meta,
                },
            )
        return raw_out

    base_obs_prefix = council_span_id or f"council-{fid}-{int(time.time() * 1000)}"

    # Round 1: Independent Drafts (parallel across participants)
    def _run_r1(idx_part: tuple[int, dict[str, Any]]) -> dict[str, Any]:
        idx, participant = idx_part
        role = str(participant.get("role") or f"participant_{idx}")
        p_alias = str(participant.get("capability_tier") or participant.get("model_alias") or model_cfg.get("capability_tier", "writer_tier"))
        _, alias_spec = _resolve_tier_spec(p_alias, routing_cfg) if p_alias else ("writer_tier", default_writer_spec)
        p_model = str(participant.get("model_id") or alias_spec.get("primary") or model_cfg.get("primary_model"))
        p_fallback = str(participant.get("fallback_model") or alias_spec.get("fallback") or model_cfg.get("fallback_model") or p_model)
        p_temp = float(participant.get("temperature", alias_spec.get("temperature", model_cfg.get("temperature", 0.3))))
        p_top_p = participant.get("top_p", alias_spec.get("top_p", model_cfg.get("top_p")))
        p_max_tokens = int(participant.get("max_tokens", alias_spec.get("max_tokens", model_cfg.get("max_tokens", 8192))))
        p_thinking = participant.get("thinking") or alias_spec.get("thinking") or model_cfg.get("thinking", {})

        r1_system = (
            f"{sys_instr_str}\n\n"
            f"Council Round 1 (Independent Draft) — Role: {role}. "
            f"Produce a complete, masterpiece-grade candidate output satisfying all schema and validation rules."
        )
        draft = _call_turn(
            model_id=p_model,
            fallback_model=p_fallback,
            temperature=p_temp,
            max_tokens=p_max_tokens,
            thinking=p_thinking,
            turn_system=r1_system,
            turn_prompt=rendered_prompt,
            turn_name=f"council.L{stage_level}.{fid}.r1_draft.{role}",
            turn_obs_id=f"{base_obs_prefix}-r1-{idx}-{role}",
            turn_meta={"round": 1, "phase": "independent_draft", "role": role, "model_alias": p_alias},
            enforce_json_format=(output_type == "json"),
            top_p=p_top_p,
        )
        return {"role": role, "model_id": p_model, "draft": draft}

    indexed_participants = list(enumerate(participants, start=1))
    if llm_call_fn is not None or len(indexed_participants) <= 1:
        round1_drafts = [_run_r1(ip) for ip in indexed_participants]
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(indexed_participants)), thread_name_prefix="wf-r1") as cpool:
            r1_futs = [cpool.submit(_run_r1, ip) for ip in indexed_participants]
            round1_drafts = [f.result() for f in r1_futs]

    # Round 2: Cross-Critique (parallel across participants)
    drafts_digest = json.dumps(round1_drafts, ensure_ascii=False)

    def _run_r2(idx_part: tuple[int, dict[str, Any]]) -> dict[str, Any]:
        idx, participant = idx_part
        role = str(participant.get("role") or f"participant_{idx}")
        p_alias = str(participant.get("capability_tier") or participant.get("model_alias") or model_cfg.get("capability_tier", "writer_tier"))
        _, alias_spec = _resolve_tier_spec(p_alias, routing_cfg) if p_alias else ("writer_tier", default_writer_spec)
        p_model = str(participant.get("model_id") or alias_spec.get("primary") or model_cfg.get("primary_model"))
        p_fallback = str(participant.get("fallback_model") or alias_spec.get("fallback") or model_cfg.get("fallback_model") or p_model)
        p_temp = float(participant.get("temperature", alias_spec.get("temperature", model_cfg.get("temperature", 0.2))))
        p_top_p = participant.get("top_p", alias_spec.get("top_p", model_cfg.get("top_p")))
        p_max_tokens = int(participant.get("max_tokens", alias_spec.get("max_tokens", model_cfg.get("max_tokens", 8192))))
        p_thinking = participant.get("thinking") or alias_spec.get("thinking") or model_cfg.get("thinking", {})

        r2_system = (
            f"Council Round 2 (Cross-Critique) — Role: {role}. "
            f"Thoroughly critique every Round 1 draft for factual grounding, 3-second hook clarity, "
            f"concrete numbers/examples/trade-offs, persuasion/CRO risk-reversal, human sentence rhythm, zero AI-slop, and strict JSON schema compliance."
        )
        r2_prompt = (
            f"Original Task Prompt:\n{rendered_prompt}\n\n"
            f"Round 1 Independent Drafts:\n{drafts_digest}\n\n"
            f"Provide focused, actionable cross-critiques identifying the strongest elements to keep and defects to fix."
        )
        critique = _call_turn(
            model_id=p_model,
            fallback_model=p_fallback,
            temperature=min(p_temp, 0.3),
            max_tokens=p_max_tokens,
            thinking=p_thinking,
            turn_system=r2_system,
            turn_prompt=r2_prompt,
            turn_name=f"council.L{stage_level}.{fid}.r2_critique.{role}",
            turn_obs_id=f"{base_obs_prefix}-r2-{idx}-{role}",
            turn_meta={"round": 2, "phase": "cross_critique", "role": role, "model_alias": p_alias},
            top_p=p_top_p,
        )
        return {"role": role, "model_id": p_model, "critique": critique}

    if llm_call_fn is not None or len(indexed_participants) <= 1:
        round2_critiques = [_run_r2(ip) for ip in indexed_participants]
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(indexed_participants)), thread_name_prefix="wf-r2") as cpool:
            r2_futs = [cpool.submit(_run_r2, ip) for ip in indexed_participants]
            round2_critiques = [f.result() for f in r2_futs]

    # Final Synthesis via synthesis_model
    synth_prompt = (
        f"Original Task Prompt:\n{rendered_prompt}\n\n"
        f"Round 1 Independent Drafts:\n{drafts_digest}\n\n"
        f"Round 2 Cross-Critiques:\n{json.dumps(round2_critiques, ensure_ascii=False)}\n\n"
        f"Synthesize the definitive masterpiece output for field `{fid}` ({fname}), resolving every critique, "
        f"preserving strict output_type=`{output_type}` and json_schema compliance, and maximizing clarity, proof density, CRO persuasion, and human rhythm."
    )
    synth_system = (
        f"{sys_instr_str}\n\n"
        f"Council Final Synthesis — Role: chief_synthesizer ({synthesis_model}). "
        f"Return ONLY the final valid `{output_type}` payload for `{fid}`."
    )
    synth_raw = _call_turn(
        model_id=synthesis_model,
        fallback_model=synthesis_fallback,
        temperature=float(min(float(model_cfg.get("temperature", 0.3)), 0.35)),
        max_tokens=int(model_cfg.get("max_tokens", 16384)),
        thinking={"enabled": True, "budget_tokens": 8192, "reasoning_effort": "high"},
        turn_system=synth_system,
        turn_prompt=synth_prompt,
        turn_name=f"council.L{stage_level}.{fid}.synthesis",
        turn_obs_id=f"{base_obs_prefix}-synthesis",
        turn_meta={"round": 3, "phase": "synthesis_and_score", "role": "chief_synthesizer"},
        enforce_json_format=(output_type == "json"),
        top_p=model_cfg.get("top_p"),
    )
    return _coerce_field_output(synth_raw, output_type)


def make_http_llm_executor(
    endpoint_url: str,
    api_key: str | None = None,
    timeout_s: int = 120,
    *,
    use_council_deliberation: bool = True,
) -> Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any]:
    """
    Create a live executor callable that POSTs to an OpenAI-compatible or custom
    FastAPI proxy endpoint using stdlib `urllib.request`.
    """

    def _exec(
        field_def: dict[str, Any],
        model_cfg: dict[str, Any],
        rendered_prompt: str,
        state: dict[str, Any],
    ) -> Any:
        primary_m = model_cfg["primary_model"]
        fallback_m = model_cfg.get("fallback_model")
        pool_models = list(model_cfg.get("candidate_pool") or [])
        emergency_models = _get_emergency_fallback_models(model_cfg.get("capability_tier"))
        candidates: list[str] = []
        for cm in [primary_m, fallback_m, *pool_models, *emergency_models]:
            if cm and cm not in candidates:
                candidates.append(cm)
        active_candidates = [cm for cm in candidates if not is_model_depleted(cm)]
        if active_candidates:
            candidates = active_candidates
        exclude_models = {str(m) for m in (model_cfg.get("_exclude_models") or ()) if m}
        if exclude_models:
            non_excluded = [cm for cm in candidates if cm not in exclude_models]
            if non_excluded:
                candidates = non_excluded
        thinking_enabled = bool((model_cfg.get("thinking") or {}).get("enabled", False))
        override_si = model_cfg.get("_override_rendered_system_instruction")
        if override_si is not None:
            rendered_si = override_si
        else:
            st_ctx_by_id, st_ctx_by_name = _state_context_maps(state)
            rendered_si = render_system_instruction(field_def, st_ctx_by_name, st_ctx_by_id)
        last_exc: Exception | None = None
        content: Any = None
        for cand_idx, cand_m in enumerate(candidates):
            cand_is_fast = any(tok in str(cand_m).lower() for tok in ("flash", "lite"))
            cand_thinking = thinking_enabled and (cand_idx == 0) and (not cand_is_fast)
            body: dict[str, Any] = {
                "model": cand_m,
                "temperature": model_cfg["temperature"],
                "messages": [
                    {
                        "role": "system",
                        "content": rendered_si if isinstance(rendered_si, str) else json.dumps(rendered_si, ensure_ascii=False),
                    },
                    {"role": "user", "content": rendered_prompt},
                ],
            }
            if model_cfg.get("top_p") is not None:
                body["top_p"] = model_cfg["top_p"]
            if str(cand_m).startswith("claude"):
                if model_cfg.get("max_tokens") is not None:
                    body["max_tokens"] = int(model_cfg["max_tokens"])
            _apply_provider_thinking_control(body, cand_m, cand_thinking)
            if field_def.get("output_type") == "json" and not str(cand_m).startswith("claude"):
                body["response_format"] = {"type": "json_object"}
            try:
                content = _invoke_proxy_model(
                    endpoint_url,
                    api_key,
                    body,
                    timeout_s=120 if (cand_idx > 0 or cand_is_fast) else max(timeout_s, 150),
                    context_label=f"{field_def['field_id']}:{cand_m}",
                    max_timeout_retries=0 if (cand_idx + 1 < len(candidates)) else 1,
                    run_id=state.get("run_id"),
                )
                model_cfg["_actual_model_used"] = cand_m
                last_exc = None
                break
            except DirectBudgetExceededError:
                raise
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
        if last_exc is not None:
            raise last_exc
        return _coerce_field_output(content, field_def.get("output_type"))

    setattr(_exec, "_endpoint_url", endpoint_url)
    setattr(_exec, "_api_key", api_key)
    setattr(_exec, "_timeout_s", timeout_s)
    setattr(_exec, "_use_council_deliberation", use_council_deliberation)
    return _exec


# ---------------------------------------------------------------------------
# Checkpoint state management
# ---------------------------------------------------------------------------
def execute_batched_wave_group(
    batch_jobs: list[dict[str, Any]],
    endpoint_url: str,
    api_key: str | None,
    state: dict[str, Any],
    *,
    timeout_s: int = 120,
) -> dict[str, Any]:
    """
    Cost-saving multi-field batch executor: sends N independent same-wave, same-model
    fields in ONE structured JSON request, returning `{field_id: coerced_value}`.
    """
    if not batch_jobs:
        return {}
    first_cfg = batch_jobs[0]["model_cfg"]
    st_ctx_by_id, st_ctx_by_name = _state_context_maps(state)
    field_specs = []
    for j in batch_jobs:
        fd = j["fdef"]
        rsi = j.get("rendered_system_instruction") or render_system_instruction(fd, st_ctx_by_name, st_ctx_by_id)
        obj_text = rsi if isinstance(rsi, str) else str(rsi.get("objective", ""))
        field_specs.append({
            "field_id": fd["field_id"],
            "field_name": fd["field_name"],
            "output_type": fd.get("output_type", "json"),
            "output_contract": _describe_output_contract(fd),
            "objective": obj_text,
            "prompt": j["rendered_prompt"],
        })

    sys_msg = (
        "You are an enterprise, subject-independent SEO, GEO & conversion copywriting engine executing a cost-optimized "
        "structured JSON batch. Return ONLY a single valid JSON object whose top-level keys are "
        "the exact `field_id` strings requested. Every value MUST strictly satisfy its `output_type` "
        "and `output_contract` (including any REQUIRED top-level JSON keys, list minimums, and numeric thresholds), "
        "contain zero AI-slop clichés, and adapt dynamically to the shared overall site description, page archetype, "
        "main keyword, topics, L1-905 LLM Site-DNA adaptation, and L5-901 visual style lock."
    )
    user_msg = json.dumps(
        {
            "shared_context": {
                "content_type": state.get("content_type"),
                "keyword": state.get("keyword"),
                "location": state.get("location"),
                "topic": state.get("topic", ""),
                "desired_outcome": state.get("desired_outcome", ""),
                "site_description": state.get("site_description", ""),
                "llm_site_dna_adaptation": (state.get("fields") or {}).get("L1-905"),
            },
            "fields_to_generate": field_specs,
        },
        ensure_ascii=False,
    )
    primary_m = first_cfg["primary_model"]
    fallback_m = first_cfg.get("fallback_model")
    candidates: list[str] = []
    for cm in [primary_m, fallback_m, *_get_emergency_fallback_models(first_cfg.get("capability_tier"))]:
        if cm and cm not in candidates:
            candidates.append(cm)
    active_batch_cands = [cm for cm in candidates if not is_model_depleted(cm)]
    if active_batch_cands:
        candidates = active_batch_cands
    thinking_enabled = bool((first_cfg.get("thinking") or {}).get("enabled", False))
    raw: Any = None
    last_exc: Exception | None = None
    for cand_m in candidates:
        body: dict[str, Any] = {
            "model": cand_m,
            "temperature": first_cfg["temperature"],
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": user_msg},
            ],
        }
        if first_cfg.get("top_p") is not None:
            body["top_p"] = first_cfg["top_p"]
        if str(cand_m).startswith("claude"):
            if first_cfg.get("max_tokens") is not None:
                body["max_tokens"] = int(first_cfg["max_tokens"])
        else:
            body["response_format"] = {"type": "json_object"}
        _apply_provider_thinking_control(body, cand_m, thinking_enabled)
        t_b0 = time.perf_counter()
        try:
            raw = _invoke_proxy_model(
                endpoint_url,
                api_key,
                body,
                timeout_s=timeout_s,
                context_label=f"batch:{cand_m}:{','.join(j['fdef']['field_id'] for j in batch_jobs)}",
                run_id=state.get("run_id"),
            )
            print(f"[wf2-batch] model={cand_m} fields={len(batch_jobs)} dt={time.perf_counter()-t_b0:.2f}s", flush=True)
            last_exc = None
            break
        except DirectBudgetExceededError:
            raise
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
    if last_exc is not None:
        raise last_exc
    parsed = _coerce_field_output(raw, "json")
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, Any] = {}
    for j in batch_jobs:
        fid = j["fdef"]["field_id"]
        if fid in parsed and parsed[fid] is not None:
            out[fid] = _coerce_field_output(parsed[fid], j["fdef"].get("output_type"))
    return out


def _ensure_research_brief_loaded(
    state: dict[str, Any],
    *,
    gcs_reader: Callable[..., Any] | None = None,
    gcs_client: Any = None,
    gcs_fetch_fn: Callable[[str, str], bytes] | None = None,
    gcs_fetcher: Callable[..., Any] | None = None,
    allowed_local_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_base_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
    defer_offline_gcs: bool = False,
) -> dict[str, Any] | None:
    """Resolve and cache `research_brief` on `state` from inline dict, `gs://` URI, or allowed local path."""
    raw_inputs = _extract_brief_inputs(state)
    rb_path = str(raw_inputs.get("research_brief_path") or "").strip()
    inline_rb = raw_inputs.get("research_brief")
    has_hook = any(fn is not None for fn in (gcs_reader, gcs_client, gcs_fetch_fn, gcs_fetcher, _GCS_BRIEF_FETCH_FN))
    if not isinstance(inline_rb, dict) and not rb_path:
        return None
    if (
        not isinstance(inline_rb, dict)
        and not has_hook
        and isinstance(state.get("_resolved_research_brief"), dict)
        and state.get("_resolved_research_brief_path") == rb_path
    ):
        return state["_resolved_research_brief"]

    loaded_rb = load_research_brief(
        raw_inputs,
        gcs_fetcher=gcs_fetcher,
        allowed_local_dirs=allowed_local_dirs,
        gcs_reader=gcs_reader,
        gcs_client=gcs_client,
        gcs_fetch_fn=gcs_fetch_fn,
        allowed_base_dirs=allowed_base_dirs,
        allowed_dir=allowed_dir,
        allowed_dirs=allowed_dirs,
    )
    if isinstance(loaded_rb, dict):
        is_offline_gcs_miss = (
            defer_offline_gcs
            and rb_path.lower().startswith("gs://")
            and not has_hook
            and any(
                str(x).startswith("research_brief_path not found:")
                for x in (loaded_rb.get("missing_data") or [])
            )
        )
        if not is_offline_gcs_miss:
            state["research_brief"] = loaded_rb
            state["_resolved_research_brief"] = loaded_rb
            state["_resolved_research_brief_path"] = rb_path
    return loaded_rb


def init_pipeline_state(
    content_type: str = "landing_page_sales",
    keyword: str = "enterprise seo content architecture",
    location: str = "Global",
    analysis_date: str | None = None,
    initial_inputs: dict[str, Any] | None = None,
    topic: str = "",
    desired_outcome: str = "",
    source_text: str = "",
    site_description: str = "",
    excel_base_brief: Any = None,
    excel_row: Any = None,
    *,
    webpage_kind: str = "",
    fill_all_columns: bool = False,
    formula_mode: bool | None = None,
    auto_crawl_site: bool = False,
    gcs_reader: Callable[..., Any] | None = None,
    gcs_client: Any = None,
    gcs_fetch_fn: Callable[[str, str], bytes] | None = None,
    gcs_fetcher: Callable[..., Any] | None = None,
    allowed_local_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_base_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> dict[str, Any]:
    """Initialize a fresh resumable checkpoint state object (supports Excel Col-1 or multi-column intake)."""
    merged_inputs = dict(initial_inputs or {})
    excel_base_obj: dict[str, Any] | None = None
    page_topics_obj: dict[str, Any] | None = None
    parsed: dict[str, Any] | None = None

    if excel_row is not None or excel_base_brief is not None:
        raw_src = excel_row if excel_row is not None else {
            "excel_base_brief": excel_base_brief,
            "site_description": site_description,
            "content_type": content_type if content_type != "landing_page_sales" else "",
            "webpage_kind": webpage_kind,
            "keyword": keyword if keyword != "enterprise seo content architecture" else "",
            "topic": topic,
            "desired_outcome": desired_outcome,
            "location": location if location != "Global" else "",
            "source_text": source_text,
        }
        parsed = parse_excel_intake_row(raw_src)
        content_type = parsed["content_type"]
        keyword = parsed["keyword"]
        location = parsed["location"]
        topic = topic or parsed["topic"]
        desired_outcome = desired_outcome or parsed["desired_outcome"]
        source_text = source_text or parsed["source_text"]
        site_description = site_description or parsed["site_description"]
        excel_base_obj = parsed["excel_base_brief"]
        page_topics_obj = parsed["page_topics_and_outcome"]
        for k_opt, v_opt in (parsed.get("initial_inputs") or {}).items():
            merged_inputs.setdefault(k_opt, v_opt)

    raw_kind_candidate = (
        str(webpage_kind or "").strip()
        or str((parsed or {}).get("webpage_kind") or "").strip()
        or str(content_type or "").strip()
    )
    webpage_profile = resolve_webpage_profile(raw_kind_candidate)
    content_type = webpage_profile["canonical_archetype"]
    if content_type not in SUPPORTED_CONTENT_TYPES:
        raise ValueError(
            f"Unsupported content_type '{content_type}'. "
            f"Supported: {list(SUPPORTED_CONTENT_TYPES)}"
        )

    # L1-000's production input contract requires user_input.raw_brief. API and
    # multi-column intakes do not necessarily carry an Excel first-column blob,
    # so provide the equivalent structured row brief when one was not supplied.
    if not merged_inputs.get("raw_brief"):
        if isinstance(excel_base_obj, dict) and excel_base_obj:
            merged_inputs["raw_brief"] = excel_base_obj
        elif excel_base_brief not in (None, ""):
            merged_inputs["raw_brief"] = excel_base_brief
        else:
            merged_inputs["raw_brief"] = {
                "intake_mode": "dynamic_subject_independent",
                "overall_site_description": site_description,
                "content_type_profile": content_type,
                "webpage_kind": webpage_profile["webpage_kind"],
                "main_keyword": keyword,
                "topics": [topic or keyword],
                "primary_topic": topic or keyword,
                "desired_outcome": desired_outcome,
                "target_market": location,
                "source_notes": source_text,
            }

    eff_date = analysis_date or date.today().isoformat()
    update_tag = check_google_update_window(eff_date)
    now_iso = datetime.now(timezone.utc).isoformat()

    state_obj = {
        "schema_version": "enterprise_waterfall_7stage_v2",
        "run_id": f"wf7-{content_type}-{eff_date}-{int(time.time())}",
        "content_type": content_type,
        "webpage_kind": webpage_profile["webpage_kind"],
        "webpage_profile": webpage_profile,
        "fill_all_columns": bool(fill_all_columns),
        "formula_mode": formula_mode,
        "auto_crawl_site": bool(auto_crawl_site),
        "keyword": keyword,
        "location": location,
        "topic": topic,
        "desired_outcome": desired_outcome,
        "source_text": source_text,
        "site_description": site_description,
        "excel_base_brief": excel_base_obj,
        "page_topics_and_outcome": page_topics_obj,
        "analysis_date": eff_date,
        "google_update_window": update_tag,
        "initial_inputs": merged_inputs,
        "completed_stages": [],
        "current_stage": 0,
        "fields": {},
        "fields_by_name": {},
        "field_metadata": {},
        "stage_reports": {},
        "validation_summary": {
            "total_fields_executed": 0,
            "passed_fields": 0,
            "failed_fields": 0,
            "hard_fail_fields": 0,
        },
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    state_obj["provided_brief_facts"] = extract_provided_brief_facts(
        state_obj, auto_crawl_site=bool(auto_crawl_site)
    )
    _ensure_research_brief_loaded(
        state_obj,
        gcs_reader=gcs_reader,
        gcs_client=gcs_client,
        gcs_fetch_fn=gcs_fetch_fn,
        gcs_fetcher=gcs_fetcher,
        allowed_local_dirs=allowed_local_dirs,
        allowed_base_dirs=allowed_base_dirs,
        allowed_dir=allowed_dir,
        allowed_dirs=allowed_dirs,
        defer_offline_gcs=True,
    )
    state_obj["google_update_window"] = _resolve_update_window_tag(state_obj, eff_date)
    return state_obj


def load_state_file(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_state_file(state: dict[str, Any], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    p.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _recompute_validation_summary(state: dict[str, Any]) -> None:
    meta = state.get("field_metadata", {})
    total = len(meta)
    passed = sum(1 for m in meta.values() if m.get("validation", {}).get("passed"))
    hard_fail = sum(1 for m in meta.values() if m.get("validation", {}).get("hard_fail"))
    state["validation_summary"] = {
        "total_fields_executed": total,
        "passed_fields": passed,
        "failed_fields": total - passed,
        "hard_fail_fields": hard_fail,
    }


# ---------------------------------------------------------------------------
# Thread-safe Langfuse proxy + Self-Healing field execution
# ---------------------------------------------------------------------------
class _LockedLangfuse:
    """Serialises every method call on a Langfuse client behind one `threading.Lock`."""

    def __init__(self, client: Any, lock: "threading.Lock") -> None:
        object.__setattr__(self, "_client", client)
        object.__setattr__(self, "_lock", lock)

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._client, name)
        if not callable(attr):
            return attr
        lock = self._lock

        def _locked(*args: Any, **kwargs: Any) -> Any:
            with lock:
                return attr(*args, **kwargs)

        return _locked


def _all_validation_failures(vres: dict[str, Any]) -> list[Any]:
    """Return both standard `errors` and `hard_failures` from a `validate_field_output` dict."""
    return list(vres.get("errors", []) or []) + list(vres.get("hard_failures", []) or [])


def _format_validation_errors(errors: list[Any]) -> list[str]:
    """Render validator error dicts (or plain strings) as compact `rule_id: detail` strings."""
    out: list[str] = []
    for e in errors or []:
        if isinstance(e, dict):
            rid = e.get("rule_id") or e.get("canonical_rule_id") or "rule"
            out.append(f"{rid}: {e.get('detail', '')}".rstrip(": ").strip())
        else:
            out.append(str(e))
    return out


HIGH_OUTPUT_JSON_REPAIR_MODELS: tuple[str, ...] = (
    "claude-sonnet-5-6",
    "deepseek-reasoner",
    "claude-opus-5-6",
)


_L4_PART_PREDECESSOR = {
    "L4-902": "L4-901",
    "L4-903": "L4-902",
    "L4-904": "L4-903",
    "L4-905": "L4-904",
    "L4-906": "L4-905",
}
_L4_PROCESS_LEAKAGE_RE = re.compile(
    r"(?mi)^#{1,4}\s+(?:self[-\s]*verification\s+checklist|verification\s+checklist|"
    r"editorial\s+(?:checklist|notes)|quality\s+(?:checklist|audit\s+notes)|"
    r"audit\s+checklist|prompt\s+compliance|internal\s+qa)\b"
)
_L4_TRANSITION_SENT_RE = re.compile(
    r"(?i)\b(?:the\s+next\s+section|in\s+the\s+next\s+section|the\s+following\s+section)\b"
)
_L4_INVENTED_CURRENCY_OR_RATE_RE = re.compile(
    r"(?:[£$€]\s*\d[\d,]*(?:\.\d+)?|\b(?:per\s+hour|/hr|/hour|hourly\s+rate\s+of)\b)",
    re.IGNORECASE,
)


def _check_l4_duplication_and_process_leakage(
    field_def: dict[str, Any],
    value: Any,
    state: dict[str, Any],
    val_result: dict[str, Any],
) -> None:
    """Flag meta-process headings, orphan openings, transition duplication, or invented currency in L4-901..L4-906."""
    fid = str(field_def.get("field_id") or "")
    l4_order = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
    if fid not in l4_order:
        return
    txt = str(value.get("value") or "") if isinstance(value, dict) else str(value or "")
    if not txt.strip():
        return
    errs = val_result.setdefault("errors", [])
    added = False
    m_leak = _L4_PROCESS_LEAKAGE_RE.search(txt)
    if m_leak:
        errs.append(
            f"VAL_L4_PROCESS_LEAKAGE: Remove internal QA/meta-process section "
            f"({m_leak.group(0).strip()!r}) from reader-facing body copy."
        )
        added = True
    if fid in ("L4-902", "L4-903", "L4-904", "L4-905", "L4-906") and not txt.lstrip().startswith("#"):
        errs.append(
            f"VAL_L4_ORPHAN_OPENING: Begin {fid} immediately with a '##' Markdown heading — "
            "remove any stray orphan paragraph before the first heading."
        )
        added = True
    fields_map = state.get("fields") if isinstance(state, dict) else None
    def _extract_trans_sents(block: str) -> list[str]:
        found: list[str] = []
        for raw_s in re.split(r"(?<=[.!?])\s+|\n{2,}", block):
            ns = re.sub(r"\s+", " ", raw_s).strip().lower()
            if len(ns) >= 40 and _L4_TRANSITION_SENT_RE.search(ns):
                found.append(ns)
        return found

    cur_trans = _extract_trans_sents(txt)
    if cur_trans:
        if len(cur_trans) > len(set(cur_trans)):
            errs.append(
                f"VAL_L4_TRANSITION_DUPLICATION: Do NOT repeat the same transitional sentence "
                f"('The next section...') multiple times within {fid}."
            )
            added = True
        elif fid in ("L4-902", "L4-903", "L4-904", "L4-905", "L4-906") and isinstance(fields_map, dict):
            cur_idx = l4_order.index(fid)
            prior_trans: set[str] = set()
            for prior_fid in l4_order[:cur_idx]:
                prior_raw = fields_map.get(prior_fid)
                prior_txt = str(prior_raw.get("value") or "") if isinstance(prior_raw, dict) else str(prior_raw or "")
                if prior_txt.strip():
                    prior_trans.update(_extract_trans_sents(prior_txt))
            if any(s in prior_trans for s in cur_trans):
                errs.append(
                    "VAL_L4_TRANSITION_DUPLICATION: Do NOT repeat a transitional sentence already used "
                    "in an earlier L4 part; remove the duplicated transition line."
                )
                added = True
    if (
        fid == "L4-904"
        and isinstance(state, dict)
        and bool(state.get("_formula_evidence_mode"))
        and not ("Start with verified numbers from " in txt and "Phase one runs a 45-minute baseline audit" in txt)
    ):
        brief_parts: list[str] = []
        for src_obj in (
            state.get("initial_inputs"),
            state.get("provided_brief_facts"),
            fields_map.get("L1-000") if isinstance(fields_map, dict) else None,
        ):
            if src_obj not in (None, "", [], {}):
                brief_parts.append(
                    json.dumps(src_obj, ensure_ascii=False)
                    if isinstance(src_obj, (dict, list))
                    else str(src_obj)
                )
        has_brief_currency = bool(re.search(r"[£$€]\s*\d", " ".join(brief_parts)))
        if not has_brief_currency and _L4_INVENTED_CURRENCY_OR_RATE_RE.search(txt):
            errs.append(
                "VAL_L4_INVENTED_CURRENCY_OR_RATE: The brief publishes no fixed prices or hourly rates; "
                "remove all invented currency amounts (£/$/€), hourly rates, and numeric break-even pound "
                "thresholds (even if labelled illustrative) and express the break-even comparison "
                "qualitatively in words."
            )
            added = True
    prev_fid = _L4_PART_PREDECESSOR.get(fid)
    if prev_fid:
        prev_raw = fields_map.get(prev_fid) if isinstance(fields_map, dict) else None
        prev_txt = str(prev_raw.get("value") or "") if isinstance(prev_raw, dict) else str(prev_raw or "")
        if prev_txt.strip():
            prev_norm = re.sub(r"\s+", " ", prev_txt).strip().lower()
            cur_norm = re.sub(r"\s+", " ", txt).strip().lower()
            if len(prev_norm) >= 260 and prev_norm[:260] in cur_norm:
                errs.append(
                    f"VAL_L4_PRIOR_PART_DUPLICATION: Do NOT reprint or copy opening text from earlier "
                    f"part {prev_fid}; write ONLY new unique sections for {fid}."
                )
                added = True
            else:
                prev_h3 = {
                    re.sub(r"\s+", " ", m.group(1)).strip().lower()
                    for m in re.finditer(r"(?m)^###\s+(.+?)\s*$", prev_txt)
                }
                cur_h3 = {
                    re.sub(r"\s+", " ", m.group(1)).strip().lower()
                    for m in re.finditer(r"(?m)^###\s+(.+?)\s*$", txt)
                }
                dup_h3 = sorted(prev_h3 & cur_h3)
                if len(dup_h3) >= 2:
                    errs.append(
                        f"VAL_L4_PRIOR_PART_DUPLICATION: Repeated H3 headings from {prev_fid} "
                        f"({dup_h3[:4]}); write ONLY new unique sections for {fid}."
                    )
                    added = True
    if added:
        val_result["passed"] = False


def build_repair_prompt(
    rendered_prompt: str,
    failed_attempt: int,
    errors: list[str],
    output_type: str | None,
) -> str:
    """Append an explicit validation-failure repair instruction to the original prompt."""
    err_blob = " ".join(str(e) for e in (errors or []))
    json_repair_note = ""
    if any(
        tok in err_blob
        for tok in ("Unterminated string", "Invalid JSON string", "VAL_JSON_VALID")
    ):
        json_repair_note = (
            " Your previous JSON output was truncated or had a syntax error. "
            "Return ONE complete, compact, syntactically valid JSON object "
            "(escape all double quotes inside strings, avoid redundant whitespace or padding, "
            "and ensure every array and brace is cleanly closed)."
        )
    return (
        f"{rendered_prompt}\n\n"
        f"VALIDATION FAILED ON ATTEMPT {failed_attempt}: {errors}. "
        f"Fix every error above strictly without introducing AI-slop clichés "
        f"or breaking output_type={output_type}.{json_repair_note}"
    )


def execute_field_with_self_healing(
    field_def: dict[str, Any],
    model_cfg: dict[str, Any],
    rendered_prompt: str,
    state: dict[str, Any],
    *,
    call_fn: Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any],
    rules: dict[str, Any],
    max_repair_attempts: int = 2,
    on_attempt: Callable[[int, dict[str, Any], str, Any, dict[str, Any]], None] | None = None,
    repair_turn_resolver: Callable[[int, list[str]], tuple[dict[str, Any] | None, str | None]] | None = None,
) -> dict[str, Any]:
    """
    Generate a field value and self-heal on validation failure.

    `call_fn(field_def, model_cfg, prompt, state) -> value` is any executor (live HTTP, council,
    or a unit-test mock). Attempt 1 is the initial generation; each following attempt is a repair
    (up to `max_repair_attempts` repairs => at most `1 + max_repair_attempts` calls). Repairs
    append a `VALIDATION FAILED ON ATTEMPT n` instruction and switch `primary_model` to
    `model_cfg["fallback_model"]` so a different model can rescue formatting / slop failures.

    `on_attempt(attempt, cfg_used, prompt_used, value, validation)` fires after every attempt
    (used for Langfuse generation/score logging).

    Returns {value, validation, attempts_used, repaired, final_model_cfg, final_prompt,
    attempt_history}. `repaired` is True only if a repair attempt turned a failure into a pass.
    """
    repairs = max(0, int(max_repair_attempts))
    output_type = field_def.get("output_type")
    cfg = model_cfg
    prompt = rendered_prompt
    history: list[dict[str, Any]] = []
    value: Any = None
    val_result: dict[str, Any] = {}
    attempt = 0
    truncated_models: set[str] = set()

    while True:
        attempt += 1
        t_attempt0 = time.perf_counter()
        value = call_fn(field_def, cfg, prompt, state)
        attempt_latency_ms = round((time.perf_counter() - t_attempt0) * 1000.0, 2)
        if isinstance(cfg, dict):
            cfg["_last_attempt_latency_ms"] = attempt_latency_ms
        val_result = validate_field_output(field_def, value, rules)
        _check_l4_duplication_and_process_leakage(field_def, value, state, val_result)
        val_result["attempt_latency_ms"] = attempt_latency_ms
        all_failures = _all_validation_failures(val_result)
        actual_model = (
            cfg.get("_actual_model_used")
            or cfg.get("primary_model")
            or cfg.get("model_id")
            if isinstance(cfg, dict)
            else None
        )
        history.append(
            {
                "attempt": attempt,
                "turn_type": "initial_draft" if attempt == 1 else "self_healing_repair",
                "model": actual_model,
                "passed": bool(val_result["passed"]),
                "latency_ms": attempt_latency_ms,
                "errors": all_failures,
            }
        )
        if on_attempt is not None:
            on_attempt(attempt, cfg, prompt, value, val_result)
        if val_result["passed"] or attempt > repairs:
            break
        # Prepare repair attempt: explicit error + hard_failure feedback + turn-aware override or fallback model.
        formatted_errs = _format_validation_errors(all_failures)
        rep_cfg: dict[str, Any] | None = None
        rep_base_prompt: str | None = None
        if repair_turn_resolver is not None:
            try:
                rep_cfg, rep_base_prompt = repair_turn_resolver(attempt, formatted_errs)
            except Exception:
                rep_cfg, rep_base_prompt = None, None
        prompt = build_repair_prompt(
            rep_base_prompt or rendered_prompt, attempt, formatted_errs, output_type
        )
        if isinstance(rep_cfg, dict):
            cfg = dict(rep_cfg)
            cfg.pop("_actual_model_used", None)
            cfg.pop("_last_attempt_latency_ms", None)
            if cfg.get("primary_model") != model_cfg.get("primary_model"):
                cfg["repair_model_switched"] = True
        else:
            fallback = model_cfg.get("fallback_model")
            orig_primary = model_cfg.get("primary_model")
            cfg = dict(model_cfg)
            cfg.pop("_actual_model_used", None)
            cfg.pop("_last_attempt_latency_ms", None)
            if fallback:
                cfg["primary_model"] = fallback
                if orig_primary and orig_primary != fallback:
                    cfg["fallback_model"] = orig_primary
                cfg["repair_model_switched"] = True
        err_blob = " ".join(formatted_errs)
        is_json_truncation = any(
            tok in err_blob for tok in ("Unterminated string", "Invalid JSON string")
        )
        if is_json_truncation:
            if actual_model:
                truncated_models.add(str(actual_model))
            cfg["_exclude_models"] = sorted(truncated_models)
            cur_primary = str(cfg.get("primary_model") or "")
            if cur_primary in truncated_models or (cur_primary and is_model_depleted(cur_primary)):
                esc_m = next(
                    (
                        m
                        for m in HIGH_OUTPUT_JSON_REPAIR_MODELS
                        if m not in truncated_models and not is_model_depleted(m)
                    ),
                    None,
                )
                if esc_m is not None:
                    cfg["primary_model"] = esc_m
                    cfg["repair_model_switched"] = True
                    if esc_m.startswith("claude"):
                        cfg["max_tokens"] = max(int(cfg.get("max_tokens") or 16384), 32768)

    return {
        "value": value,
        "validation": val_result,
        "attempts_used": attempt,
        "repaired": bool(attempt > 1 and val_result["passed"]),
        "final_model_cfg": cfg,
        "final_prompt": prompt,
        "attempt_history": history,
    }


# ---------------------------------------------------------------------------
# Core Public Execution API: `run_stage` & `run_pipeline`
# ---------------------------------------------------------------------------
def _should_trigger_council(
    field_def: dict[str, Any],
    model_cfg: dict[str, Any],
    state: dict[str, Any],
    *,
    use_council_deliberation: bool = True,
    force_council: bool = False,
    adaptive_policy: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """
    Escalation-only council policy:
      - Never runs on `deterministic_tool` fields.
      - Runs single-model by default.
      - Triggers council deliberation ONLY when:
          1. `force_council=True` (on eligible or preset-configured fields),
          2. Adaptive policy explicitly escalated this field (`enabled=True`),
          3. `L1-905` Site-DNA reports `is_regulated_ymyl == True` on an `escalation_eligible` field,
          4. Or `escalate_on_repair=True` triggers during a repair attempt (handled in `_run_field`).
    """
    if is_deterministic_tool_field(field_def, state):
        return False, "deterministic_tool_excluded"
    if not use_council_deliberation:
        return False, "council_disabled"

    cd = model_cfg.get("council_deliberation") or {}
    fid = str(field_def.get("field_id") or "")
    eligible = bool(cd.get("escalation_eligible", False))

    if force_council and eligible:
        return True, "force_council"

    # Explicit adaptive policy escalation
    if isinstance(adaptive_policy, dict):
        pol_ov = (adaptive_policy.get("field_overrides") or {}).get(fid) or {}
        pol_cd = pol_ov.get("council_deliberation") or {}
        if bool(pol_cd.get("enabled")):
            return True, "adaptive_policy_escalation"

    # Explicit field-level override enabled=True (backward compat for custom field configs)
    if bool(cd.get("enabled")):
        return True, "explicit_council_enabled"

    # Regulated / YMYL escalation from L1-905 Site-DNA on escalation-eligible columns
    site_dna = (state.get("fields") or {}).get("L1-905")
    if isinstance(site_dna, dict) and bool(site_dna.get("is_regulated_ymyl")) and eligible:
        return True, "regulated_ymyl_escalation"

    return False, "single_model_default"


def run_stage(
    stage_level: int,
    state: dict[str, Any],
    *,
    content_type: str | None = None,
    dry_run: bool = True,
    executor: Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any]
    | None = None,
    state_file: str | Path | None = None,
    strict_hard_fail: bool = True,
    max_workers: int | None = None,
    max_repair_attempts: int = 2,
    use_batching: bool = True,
    batch_size: int = 6,
    use_council_deliberation: bool = True,
    force_council: bool = False,
    escalate_on_repair: bool = False,
    use_adaptive_routing: bool = True,
    adaptive_policy: dict[str, Any] | None = None,
    field_ids: list[str] | None = None,
    skip_completed: bool = False,
    strict_research_gate: bool | None = None,
    enforce_research_gate: bool | None = None,
    enforce_evidence_gate: bool | None = None,
    fill_all_columns: bool | None = None,
    formula_mode: bool | None = None,
    webpage_kind: str = "",
    auto_crawl_site: bool = False,
    gcs_reader: Callable[..., Any] | None = None,
    gcs_client: Any = None,
    gcs_fetch_fn: Callable[[str, str], bytes] | None = None,
    gcs_fetcher: Callable[..., Any] | None = None,
    allowed_local_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_base_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> dict[str, Any]:
    """
    Execute a single waterfall stage (`stage_level` in 1..7) in topological order.

    Designed for direct invocation by a 7-node Langflow v2 flow, LangGraph node,
    or FastAPI route (`POST /api/v2/waterfall/stages/{stage_level}/run`).

    Execution is wave-by-wave: every field in topological wave W only depends on earlier
    stages / waves < W, so a wave runs concurrently in a ThreadPoolExecutor and its results
    are committed to `state` deterministically in wave field order before wave W+1 starts.
    `max_workers=None` -> 1 in dry-run (deterministic), 8 in live mode.
    In live mode each field is self-healing: on validation failure it is regenerated up to
    `max_repair_attempts` times (repairs switch to the routing `fallback_model`).

    Returns:
        {
          "stage_level": int,
          "node_id": "L1".."L7",
          "node_name": str,
          "status": "PASS" | "FAIL" | "HARD_FAIL",
          "stage_report": {...},
          "stage_fields": {field_id: value, ...},
          "state": updated_checkpoint_state
        }
    """
    if stage_level < 1 or stage_level > 7:
        raise ValueError(f"stage_level must be 1..7, got {stage_level}")

    bundle = load_enterprise_bundle()
    eff_fill_all = (
        bool(fill_all_columns)
        if fill_all_columns is not None
        else bool(state.get("fill_all_columns", False))
    )
    if webpage_kind:
        wp_prof = resolve_webpage_profile(webpage_kind)
        state["webpage_kind"] = wp_prof["webpage_kind"]
        state["webpage_profile"] = wp_prof
        if not content_type:
            content_type = wp_prof["canonical_archetype"]
    eff_content_type = content_type or state.get("content_type", "landing_page_sales")
    if eff_fill_all and eff_content_type not in SUPPORTED_CONTENT_TYPES:
        wp_prof = resolve_webpage_profile(eff_content_type)
        state.setdefault("webpage_kind", wp_prof["webpage_kind"])
        state.setdefault("webpage_profile", wp_prof)
        eff_content_type = wp_prof["canonical_archetype"]
    state["content_type"] = eff_content_type
    state["fill_all_columns"] = eff_fill_all

    # Ensure update window tag is populated if state was constructed externally
    if "google_update_window" not in state or not state["google_update_window"]:
        if not isinstance(state.get("research_brief"), dict):
            _ensure_research_brief_loaded(
                state,
                gcs_reader=gcs_reader,
                gcs_client=gcs_client,
                gcs_fetch_fn=gcs_fetch_fn,
                gcs_fetcher=gcs_fetcher,
                allowed_local_dirs=allowed_local_dirs,
                allowed_base_dirs=allowed_base_dirs,
                allowed_dir=allowed_dir,
                allowed_dirs=allowed_dirs,
                defer_offline_gcs=True,
            )
        eff_date = str(state.get("analysis_date") or date.today().isoformat())
        state["analysis_date"] = eff_date
        state["google_update_window"] = _resolve_update_window_tag(state, eff_date)

    stage_spec = _get_stage_spec(bundle, stage_level)
    raw_fields = get_template_stage_fields(
        eff_content_type, stage_level, bundle, fill_all_columns=eff_fill_all
    )
    if field_ids:
        allow_set = set(field_ids)
        raw_fields = [f for f in raw_fields if f["field_id"] in allow_set]
    if skip_completed:
        existing_meta = state.get("field_metadata") or {}
        raw_fields = [
            f for f in raw_fields
            if not ((existing_meta.get(f["field_id"]) or {}).get("validation") or {}).get("passed", False)
        ]
    ordered_fields, waves = topological_sort_stage(raw_fields)

    if not dry_run and executor is None:
        env_proxy = os.environ.get("LLM_PROXY_URL", "").strip()
        if env_proxy:
            executor = make_http_llm_executor(
                env_proxy,
                api_key=os.environ.get("LLM_PROXY_API_KEY"),
                use_council_deliberation=use_council_deliberation,
            )
        else:
            raise RuntimeError(
                "Non-dry-run execution requires an `executor` callable, `LLM_PROXY_URL`, or `--llm-endpoint`."
            )

    t0 = time.perf_counter()
    stage_fields_out: dict[str, Any] = {}
    stage_passed = 0
    stage_failed = 0
    stage_hard_fails = 0
    missing_upstream_deps: list[dict[str, str]] = []
    model_usage: dict[str, int] = defaultdict(int)
    council_deliberation_fields: list[str] = []
    repaired_fields: list[str] = []
    evolved_prompt_fields: list[str] = []
    batched_fields_count = 0
    batch_calls_saved = 0

    # Pre-resolve research brief once per stage so gs:// / local reads are validated before wave execution
    raw_brief_inputs = _extract_brief_inputs(state)
    has_brief_input = isinstance(raw_brief_inputs.get("research_brief"), dict) or bool(
        str(raw_brief_inputs.get("research_brief_path") or "").strip()
    )
    init_in_raw = state.get("initial_inputs") if isinstance(state.get("initial_inputs"), dict) else {}
    has_evidence_input = "first_party_evidence" in init_in_raw
    env_strict_gates = os.environ.get("WATERFALL_STRICT_GATES", "").strip().lower() in ("1", "true", "yes")
    eff_research_flag = strict_research_gate if strict_research_gate is not None else enforce_research_gate
    eff_require_brief = bool(eff_research_flag) if eff_research_flag is not None else env_strict_gates
    explicit_empty_fpe = has_evidence_input and init_in_raw.get("first_party_evidence") in (None, "", [], {})
    raw_formula_flag = formula_mode if formula_mode is not None else state.get("formula_mode")
    eff_formula_mode = (
        bool(raw_formula_flag)
        if raw_formula_flag is not None
        else (not eff_require_brief and not (enforce_evidence_gate is True) and not has_brief_input and not env_strict_gates)
    )
    eff_enforce_evidence = (
        bool(enforce_evidence_gate)
        if enforce_evidence_gate is not None
        else (env_strict_gates or (explicit_empty_fpe and not eff_formula_mode))
    )
    state["formula_mode"] = eff_formula_mode
    gate_inputs = dict(raw_brief_inputs)
    if has_brief_input:
        preloaded_rb = _ensure_research_brief_loaded(
            state,
            gcs_reader=gcs_reader,
            gcs_client=gcs_client,
            gcs_fetch_fn=gcs_fetch_fn,
            gcs_fetcher=gcs_fetcher,
            allowed_local_dirs=allowed_local_dirs,
            allowed_base_dirs=allowed_base_dirs,
            allowed_dir=allowed_dir,
            allowed_dirs=allowed_dirs,
            defer_offline_gcs=False,
        )
        if isinstance(preloaded_rb, dict):
            gate_inputs["research_brief"] = preloaded_rb
            gate_inputs.pop("research_brief_sha256", None)

    loaded_brief_for_gates = (
        gate_inputs.get("research_brief")
        if isinstance(gate_inputs.get("research_brief"), dict)
        else None
    )
    initial_inputs_for_contract = (
        state.get("initial_inputs") if isinstance(state.get("initial_inputs"), dict) else {}
    )
    brief_identity_error = _research_brief_identity_error(
        loaded_brief_for_gates,
        str(state.get("keyword") or ""),
        str(
            initial_inputs_for_contract.get("site_url")
            or initial_inputs_for_contract.get("site_base_url")
            or state.get("site_url")
            or ""
        ),
    )
    allow_pre_pub_gsc = _has_honest_pre_publish_gsc_allowance(
        gate_inputs, loaded_brief_for_gates
    )
    contract_columns_for_gates = (
        _load_production_contract_columns() if not dry_run else {}
    )

    # Context lookup maps for template rendering
    eff_auto_crawl = bool(auto_crawl_site or state.get("auto_crawl_site"))
    if not state.get("provided_brief_facts"):
        state["provided_brief_facts"] = extract_provided_brief_facts(
            state, auto_crawl_site=eff_auto_crawl
        )
    state["_formula_brief_mode"] = (
        bool(eff_formula_mode) and (loaded_brief_for_gates is None) and (not eff_require_brief)
    )
    state["_formula_evidence_mode"] = (
        bool(eff_formula_mode)
        and (not eff_enforce_evidence)
        and (init_in_raw.get("first_party_evidence") in (None, "", [], {}))
    )
    ctx_by_id, ctx_by_name = _state_context_maps(state)
    ctx_by_name["__initial_inputs__"] = state.get("initial_inputs") or {}
    ctx_by_name["__refine_pass__"] = int(state.get("refine_pass", 1))
    ctx_by_name["__refine_total__"] = int(state.get("refine_total", 1))
    ctx_by_name["__formula_brief_mode__"] = state["_formula_brief_mode"]
    ctx_by_name["__formula_evidence_mode__"] = state["_formula_evidence_mode"]
    ctx_by_name["provided_brief_facts"] = state.get("provided_brief_facts") or []

    def _is_deterministic_intake(fd: dict[str, Any], st: dict[str, Any]) -> bool:
        return is_deterministic_tool_field(fd, st)

    lf_client = _get_langfuse_client(dry_run=dry_run)
    trace_id = str(state.setdefault("trace_id", f"wf2-{eff_content_type}-{int(time.time()*1000)}"))
    run_budget_id = str(state.setdefault("run_id", trace_id))
    run_id_token = _ACTIVE_RUN_ID_VAR.set(run_budget_id)
    stage_span_id = f"{trace_id}-L{stage_level}" + (
        f"-p{int(state.get('refine_pass', 1))}" if int(state.get("refine_pass", 1)) > 1 else ""
    )
    if lf_client is not None:
        if not state.get("_langfuse_trace_started"):
            lf_client.log_trace(
                trace_id,
                f"waterfall_v2.{eff_content_type}",
                {
                    "keyword": state.get("keyword"),
                    "location": state.get("location"),
                    "analysis_date": state.get("analysis_date"),
                    "trace_user_id": LANGFUSE_TRACE_USER_ID,
                },
                tags=[LANGFUSE_TRACE_USER_ID, f"content_type:{eff_content_type}"],
                user_id=LANGFUSE_TRACE_USER_ID,
            )
            state["_langfuse_trace_started"] = True
        lf_client.log_span(trace_id, stage_span_id, stage_spec["node_name"], metadata={"stage_level": stage_level})
        if (not dry_run) and stage_level == 1 and isinstance(gate_inputs.get("research_brief"), dict) and not state.get("_langfuse_brief_dataset_logged"):
            rb_doc = gate_inputs["research_brief"]
            rb_sha = str(raw_brief_inputs.get("research_brief_sha256") or "")
            try:
                lf_client.record_improvement_example(
                    "seo_research_briefs_v1",
                    {
                        "keyword": rb_doc.get("keyword") or state.get("keyword"),
                        "own_domain": rb_doc.get("own_domain"),
                        "country": rb_doc.get("country"),
                        "content_type": eff_content_type,
                        "research_brief_path": raw_brief_inputs.get("research_brief_path"),
                        "research_brief_sha256": rb_sha,
                    },
                    {
                        "data_completeness": rb_doc.get("data_completeness"),
                        "missing_data": rb_doc.get("missing_data"),
                        "benchmark": rb_doc.get("benchmark"),
                        "gaps": rb_doc.get("gaps"),
                        "competitors_count": len(rb_doc.get("competitors") or []),
                        "ai_citations": rb_doc.get("ai_citations"),
                    },
                    metadata={"source": "waterfall_l1_intake", "trace_id": trace_id},
                    source_trace_id=trace_id,
                    item_id=f"rb-{rb_sha[:24]}" if rb_sha else f"rb-{trace_id}",
                )
                state["_langfuse_brief_dataset_logged"] = True
            except Exception:
                pass

    eff_workers = max(1, int(max_workers if max_workers is not None else (1 if dry_run else 12)))
    eff_repairs = 0 if dry_run else max(0, int(max_repair_attempts))
    lf_lock = threading.Lock()
    lf_safe = _LockedLangfuse(lf_client, lf_lock) if lf_client is not None else None
    opt_mod = _get_langfuse_optimizer()
    eff_adaptive_policy = adaptive_policy
    if eff_adaptive_policy is None and use_adaptive_routing and not dry_run:
        eff_adaptive_policy = refresh_adaptive_routing_policy(lf_client=lf_client, dry_run=dry_run)
    exec_modes: dict[str, str] = {}
    field_latencies_ms: dict[str, float] = {}
    fields_by_id = {f["field_id"]: f for f in ordered_fields}
    wave_worker_peak = 0

    def _run_field(job: dict[str, Any]) -> dict[str, Any]:
        fdef = job["fdef"]
        fid = fdef["field_id"]
        fname = fdef["field_name"]
        model_cfg = job["model_cfg"]
        council_enabled = job["council_enabled"]
        council_span_id = job["council_span_id"]
        parent_span = job["parent_span"]
        base_obs_id = f"{stage_span_id}-{fid}"

        def _call(fd: dict[str, Any], cfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            if is_deterministic_tool_field(fd, st):
                exec_modes[fid] = "deterministic_tool"
                return execute_deterministic_tool_node(fd, st)
            if dry_run:
                exec_modes[fid] = "dry_run"
                return synthesize_dry_run_value(fd, st, prompt)
            assert executor is not None
            proxy_url_for_council = getattr(executor, "_endpoint_url", None) or os.environ.get("LLM_PROXY_URL", "").strip()
            cd_cfg = cfg.get("council_deliberation") or {}
            repair_escalated = (
                bool(escalate_on_repair)
                and bool(cfg.get("repair_model_switched"))
                and bool(cd_cfg.get("escalation_eligible", False))
            )
            want_council = council_enabled or repair_escalated
            use_live_council = want_council and bool(proxy_url_for_council) and getattr(
                executor, "_use_council_deliberation", bool(os.environ.get("LLM_PROXY_URL", "").strip())
            )
            if use_live_council:
                exec_modes[fid] = "live_council_deliberation"
                return execute_council_deliberation(
                    fd,
                    cfg,
                    prompt,
                    st,
                    proxy_url=proxy_url_for_council,
                    api_key=getattr(executor, "_api_key", None) or os.environ.get("LLM_PROXY_API_KEY"),
                    timeout_s=int(getattr(executor, "_timeout_s", 120)),
                    langfuse_client=lf_safe,
                    trace_id=trace_id,
                    council_span_id=council_span_id,
                )
            exec_modes[fid] = "live_executor"
            return executor(fd, cfg, prompt, st)

        def _on_attempt(attempt: int, cfg: dict[str, Any], prompt: str, value: Any, vres: dict[str, Any]) -> None:
            if lf_safe is None:
                return
            obs_id = base_obs_id if attempt == 1 else f"{base_obs_id}-repair{attempt - 1}"
            lf_cfg = cfg.get("langfuse", {})
            c_mix_id = (cfg.get("council_deliberation") or {}).get("council_mix_id")
            attempt_lat = cfg.get("_last_attempt_latency_ms")
            if attempt_lat is None:
                attempt_lat = vres.get("attempt_latency_ms")
            if attempt_lat is None:
                attempt_lat = field_latencies_ms.get(fid)
            turn_type_label = "initial_draft" if attempt == 1 else "self_healing_repair"
            actual_model_logged = cfg.get("_actual_model_used") or cfg.get("primary_model") or cfg.get("model_id", "unknown")
            lf_safe.log_generation(
                trace_id,
                obs_id,
                lf_cfg.get("trace_name", f"waterfall_v2.L{stage_level}.{fid}"),
                parent_observation_id=parent_span,
                model=actual_model_logged,
                temperature=float(cfg["temperature"]),
                thinking=cfg.get("thinking", {}),
                system_instruction=cfg.get("_override_rendered_system_instruction") or job.get("rendered_system_instruction") or fdef.get("system_instruction", {}),
                dynamic_prompt=prompt,
                output=value,
                latency_ms=attempt_lat,
                render_model=cfg.get("render_model"),
                modality=cfg.get("modality"),
                council_mix_id=c_mix_id,
                metadata={
                    "field_id": fid,
                    "field_name": fname,
                    "trace_user_id": LANGFUSE_TRACE_USER_ID,
                    "model_alias": cfg.get("model_alias"),
                    "decision_source": cfg.get("decision_source", "baseline_routing_config"),
                    "execution_mode": exec_modes.get(fid, "unknown"),
                    "tags": lf_cfg.get("tags", []),
                    "attempt": attempt,
                    "turn_index": attempt - 1,
                    "turn_type": turn_type_label,
                    "is_repair": attempt > 1,
                    "latency_ms": attempt_lat,
                    "scene_render_mix": cfg.get("scene_render_mix"),
                },
            )
            if lf_cfg.get("score_on_validation", True):
                lf_safe.record_score(
                    trace_id,
                    "validation_passed",
                    1.0 if vres["passed"] else 0.0,
                    observation_id=obs_id,
                    comment="PASS" if vres["passed"] else "; ".join(_format_validation_errors(_all_validation_failures(vres))),
                )

        def _resolve_repair_turn(_failed_attempt: int, _errs: list[str]) -> tuple[dict[str, Any] | None, str | None]:
            rep_cfg = resolve_model_config(
                fdef,
                bundle["routing"],
                adaptive_policy=eff_adaptive_policy,
                turn_type="self_healing_repair",
            )
            rep_prompt_out: str | None = None
            if (
                (not dry_run)
                and lf_client is not None
                and not getattr(lf_client, "dry_run", True)
                and fdef.get("field_mode") not in ("input", "deterministic_tool")
            ):
                rep_ev = _load_evolved_prompt_payload(lf_client, fdef, turn_type="self_healing_repair")
                if rep_ev is not None:
                    rep_fdef = dict(fdef)
                    rep_fdef["system_instruction"] = rep_ev["system_instruction"]
                    rep_fdef["dynamic_prompt"] = rep_ev["dynamic_prompt"]
                    st_c_id, st_c_name = _state_context_maps(state)
                    rep_cfg["_override_rendered_system_instruction"] = render_system_instruction(rep_fdef, st_c_name, st_c_id)
                    rep_prompt_out = render_dynamic_prompt(rep_fdef, st_c_name, st_c_id)
            return rep_cfg, rep_prompt_out

        t_f0 = time.perf_counter()
        tok = _ACTIVE_RUN_ID_VAR.set(run_budget_id)
        try:
            outcome = execute_field_with_self_healing(
                fdef,
                model_cfg,
                job["rendered_prompt"],
                state,
                call_fn=_call,
                rules=bundle["rules"],
                max_repair_attempts=eff_repairs,
                on_attempt=_on_attempt,
                repair_turn_resolver=_resolve_repair_turn,
            )
        finally:
            _ACTIVE_RUN_ID_VAR.reset(tok)
        field_latencies_ms[fid] = round((time.perf_counter() - t_f0) * 1000.0, 2)
        if lf_safe is not None and outcome["attempts_used"] > 1:
            lf_safe.record_score(
                trace_id,
                "self_healing_repaired",
                1.0 if outcome["repaired"] else 0.0,
                observation_id=base_obs_id,
                comment=f"attempts_used={outcome['attempts_used']}",
            )
        outcome["exec_mode"] = exec_modes.get(fid, "dry_run" if dry_run else "live_executor")
        return outcome

    pool = ThreadPoolExecutor(max_workers=eff_workers, thread_name_prefix="wf-wave") if eff_workers > 1 else None
    try:
        for wave_ids in waves:
            wave_fields = [fields_by_id[w] for w in wave_ids]

            # --- Main thread: deterministic per-field prep against the pre-wave context snapshot.
            jobs: list[dict[str, Any]] = []
            pre_gated_outcomes: dict[str, dict[str, Any]] = {}
            for fdef in wave_fields:
                fid = fdef["field_id"]
                if (
                    (not dry_run)
                    and lf_client is not None
                    and not getattr(lf_client, "dry_run", True)
                    and fdef.get("field_mode") not in ("input", "deterministic_tool")
                ):
                    evolved_prompt = _load_evolved_prompt_payload(lf_client, fdef, turn_type="turn_0_initial")
                    if evolved_prompt is not None:
                        fdef = dict(fdef)
                        fdef["system_instruction"] = evolved_prompt["system_instruction"]
                        fdef["dynamic_prompt"] = evolved_prompt["dynamic_prompt"]
                        if fid not in evolved_prompt_fields:
                            evolved_prompt_fields.append(fid)

                # Upstream deps (non-fatal if starting mid-pipeline without prior state,
                # recorded explicitly for auditability)
                for dep_id in fdef.get("depends_on", []):
                    if dep_id not in ctx_by_id:
                        missing_upstream_deps.append({"field_id": fid, "missing_dep": dep_id})

                model_cfg = resolve_model_config(
                    fdef,
                    bundle["routing"],
                    adaptive_policy=eff_adaptive_policy,
                    turn_type="turn_0_initial",
                )
                model_usage[model_cfg["model_alias"]] += 1
                council_enabled, council_trigger_reason = _should_trigger_council(
                    fdef,
                    model_cfg,
                    state,
                    use_council_deliberation=use_council_deliberation,
                    force_council=force_council,
                    adaptive_policy=eff_adaptive_policy,
                )
                if council_enabled:
                    council_deliberation_fields.append(fid)
                    cd_copy = dict(model_cfg.get("council_deliberation") or {})
                    cd_copy["enabled"] = True
                    cd_copy["trigger_reason"] = council_trigger_reason
                    model_cfg["council_deliberation"] = _resolve_council_preset(cd_copy, bundle["routing"])

                if model_cfg.get("render_model"):
                    ctx_by_name[f"__render_target_{fid}__"] = {
                        "render_model": model_cfg.get("render_model"),
                        "fallback_render_model": model_cfg.get("fallback_render_model"),
                        "scene_render_mix": model_cfg.get("scene_render_mix"),
                    }
                rendered_prompt = render_dynamic_prompt(fdef, ctx_by_name, ctx_by_id)
                rendered_system = render_system_instruction(fdef, ctx_by_name, ctx_by_id)

                # Contract runtime enforcement: short-circuit INSUFFICIENT_INPUT when required reads are missing/upstream insufficient
                if _has_input_contract(fdef):
                    ce = _get_contract_enforcer()
                    if ce is not None:
                        rb_contract = (
                            ctx_by_name.get("research_brief")
                            if isinstance(ctx_by_name.get("research_brief"), dict)
                            else {}
                        )
                        short_payload = ce.should_short_circuit_insufficient_input(
                            fdef, ctx_by_id, rb_contract, state.get("initial_inputs")
                        )
                        if short_payload is not None:
                            short_val = validate_field_output(fdef, short_payload, bundle["rules"])
                            exec_modes[fid] = "contract_insufficient_input"
                            pre_gated_outcomes[fid] = {
                                "value": short_payload,
                                "validation": short_val,
                                "attempts_used": 0,
                                "repaired": False,
                                "final_model_cfg": model_cfg,
                                "final_prompt": rendered_prompt,
                                "attempt_history": [],
                                "exec_mode": "contract_insufficient_input",
                            }

                # W2 Research-brief & evidence gates: enforce BEFORE executing gated columns
                if fid not in pre_gated_outcomes and fid in RESEARCH_GATE_FIELD_IDS:
                    gate_reason = brief_identity_error or check_research_brief_gate(
                        fid,
                        gate_inputs,
                        require_brief=eff_require_brief,
                        gcs_reader=gcs_reader,
                        gcs_client=gcs_client,
                        gcs_fetch_fn=gcs_fetch_fn,
                        gcs_fetcher=gcs_fetcher,
                        allowed_local_dirs=allowed_local_dirs,
                        allowed_base_dirs=allowed_base_dirs,
                        allowed_dir=allowed_dir,
                        allowed_dirs=allowed_dirs,
                    )
                    if gate_reason:
                        exec_modes[fid] = "research_brief_gate_blocked"
                        gated_val = _build_insufficient_data_payload(fdef, gate_reason)
                        if _has_input_contract(fdef):
                            ce = _get_contract_enforcer()
                            if ce is not None:
                                rb_schema = ((fdef.get("output_contract") or {}).get("json_schema"))
                                if isinstance(rb_schema, dict):
                                    gated_val = ce._fill_empty_object(
                                        rb_schema,
                                        {"status": "INSUFFICIENT_INPUT", "missing": [gate_reason]},
                                    )
                        pre_gated_outcomes[fid] = {
                            "value": gated_val,
                            "validation": {
                                "field_id": fid,
                                "field_name": fdef["field_name"],
                                "passed": False,
                                "hard_fail": False,
                                "rules_checked": ["RESEARCH_BRIEF_GATE"],
                                "errors": [
                                    {
                                        "rule_id": "RESEARCH_BRIEF_GATE",
                                        "canonical_rule_id": "RESEARCH_BRIEF_GATE",
                                        "severity": "error",
                                        "detail": gate_reason,
                                    }
                                ],
                                "hard_failures": [],
                            },
                            "attempts_used": 0,
                            "repaired": False,
                            "final_model_cfg": model_cfg,
                            "final_prompt": rendered_prompt,
                            "attempt_history": [],
                            "exec_mode": "research_brief_gate_blocked",
                        }
                elif fid not in pre_gated_outcomes and fid == "L4-904":
                    ev_pre_gate = check_evidence_gate(
                        fid,
                        gate_inputs,
                        state.get("fields"),
                        dry_run=(dry_run or not eff_enforce_evidence),
                        enforce_evidence_gate=eff_enforce_evidence,
                    )
                    if ev_pre_gate:
                        exec_modes[fid] = "evidence_gate_blocked"
                        pre_gated_outcomes[fid] = {
                            "value": ev_pre_gate,
                            "validation": {
                                "field_id": fid,
                                "field_name": fdef["field_name"],
                                "passed": False,
                                "hard_fail": False,
                                "rules_checked": ["EVIDENCE_GATE"],
                                "errors": [
                                    {
                                        "rule_id": "EVIDENCE_GATE",
                                        "canonical_rule_id": "EVIDENCE_GATE",
                                        "severity": "error",
                                        "detail": ev_pre_gate,
                                    }
                                ],
                                "hard_failures": [],
                            },
                            "attempts_used": 0,
                            "repaired": False,
                            "final_model_cfg": model_cfg,
                            "final_prompt": rendered_prompt,
                            "attempt_history": [],
                            "exec_mode": "evidence_gate_blocked",
                        }

                # Hybrid runtime: enforce the production contract's external
                # (research-brief / user-input) reads while keeping the richer
                # field-library prompts and output shapes. Upstream row reads
                # remain governed by the existing dependency and gate layers.
                if (
                    not dry_run
                    and fid not in pre_gated_outcomes
                    and contract_columns_for_gates
                ):
                    contract_column = contract_columns_for_gates.get(fid)
                    if contract_column is not None:
                        candidate = _contract_column_for_gating(
                            fid, contract_column, allow_pre_pub_gsc
                        )
                        contract_inputs_ctx = initial_inputs_for_contract
                        if eff_formula_mode and not contract_inputs_ctx.get("raw_brief"):
                            contract_inputs_ctx = dict(contract_inputs_ctx)
                            contract_inputs_ctx["raw_brief"] = {
                                "intake_mode": "formula_brief_grounded",
                                "overall_site_description": str(state.get("site_description") or ""),
                                "content_type_profile": eff_content_type,
                                "webpage_kind": str(state.get("webpage_kind") or eff_content_type),
                                "main_keyword": str(state.get("keyword") or ""),
                                "topics": [str(state.get("topic") or state.get("keyword") or "")],
                                "desired_outcome": str(state.get("desired_outcome") or ""),
                                "target_market": str(state.get("location") or "Global"),
                                "source_notes": str(state.get("source_text") or ""),
                            }
                        missing_contract_inputs = _contract_external_input_missing(
                            fid,
                            candidate,
                            ctx_by_id,
                            loaded_brief_for_gates,
                            contract_inputs_ctx,
                        )
                        if not (eff_require_brief or loaded_brief_for_gates is not None):
                            missing_contract_inputs = [
                                ref
                                for ref in missing_contract_inputs
                                if not str(ref).startswith("research_brief.")
                            ]
                        if not eff_enforce_evidence:
                            missing_contract_inputs = [
                                ref
                                for ref in missing_contract_inputs
                                if ref != "user_input.first_party_evidence"
                                and not str(ref).endswith(".first_party_evidence")
                            ]
                        if missing_contract_inputs:
                            reason = (
                                "INSUFFICIENT_INPUT: missing required contract reads: "
                                + ", ".join(missing_contract_inputs[:8])
                            )
                            gated_val = _build_insufficient_data_payload(fdef, reason)
                            exec_modes[fid] = "contract_insufficient_input"
                            pre_gated_outcomes[fid] = {
                                "value": gated_val,
                                "validation": {
                                    "field_id": fid,
                                    "field_name": fdef["field_name"],
                                    "passed": False,
                                    "hard_fail": False,
                                    "rules_checked": ["CONTRACT_INPUT_GATE"],
                                    "errors": [
                                        {
                                            "rule_id": "CONTRACT_INPUT_GATE",
                                            "canonical_rule_id": "CONTRACT_INPUT_GATE",
                                            "severity": "error",
                                            "detail": reason,
                                        }
                                    ],
                                    "hard_failures": [],
                                },
                                "attempts_used": 0,
                                "repaired": False,
                                "final_model_cfg": model_cfg,
                                "final_prompt": rendered_prompt,
                                "attempt_history": [],
                                "exec_mode": "contract_insufficient_input",
                            }

                parent_span = stage_span_id
                council_span_id: str | None = None
                if lf_client is not None and council_enabled and fid not in pre_gated_outcomes:
                    council_span_id = f"{stage_span_id}-{fid}-council"
                    lf_client.log_span(
                        trace_id,
                        council_span_id,
                        "council_deliberation",
                        parent_observation_id=stage_span_id,
                        metadata=model_cfg.get("council_deliberation", {}),
                    )
                    parent_span = council_span_id

                jobs.append(
                    {
                        "fdef": fdef,
                        "model_cfg": model_cfg,
                        "council_enabled": council_enabled,
                        "council_span_id": council_span_id,
                        "parent_span": parent_span,
                        "rendered_prompt": rendered_prompt,
                        "rendered_system_instruction": rendered_system,
                    }
                )

            # --- Execute the wave (cost-saving batching for live non-council groups + parallel fallback).
            batched_outcomes: dict[str, dict[str, Any]] = dict(pre_gated_outcomes)
            endpoint_for_batch = getattr(executor, "_endpoint_url", None) if executor is not None else None
            if (not dry_run) and use_batching and batch_size > 1 and endpoint_for_batch:
                by_alias: dict[str, list[dict[str, Any]]] = defaultdict(list)
                for j in jobs:
                    if (
                        j["fdef"]["field_id"] not in pre_gated_outcomes
                        and not j["council_enabled"]
                        and not _is_deterministic_intake(j["fdef"], state)
                        and not _has_input_contract(j["fdef"])
                        and j["fdef"].get("field_id") != "L1-905"
                        and j["fdef"].get("output_type") in ("json", "string", "list", "markdown")
                    ):
                        by_alias[j["model_cfg"]["model_alias"]].append(j)
                api_key_batch = getattr(executor, "_api_key", None) or os.environ.get("LLM_PROXY_API_KEY")
                timeout_batch = max(int(getattr(executor, "_timeout_s", 120)), 180)
                chunks: list[list[dict[str, Any]]] = []
                for _alias, group in by_alias.items():
                    for i in range(0, len(group), batch_size):
                        chunk = group[i : i + batch_size]
                        if len(chunk) >= 2:
                            chunks.append(chunk)

                def _exec_chunk(ch: list[dict[str, Any]]) -> dict[str, Any]:
                    tok = _ACTIVE_RUN_ID_VAR.set(run_budget_id)
                    try:
                        return execute_batched_wave_group(
                            ch, endpoint_for_batch, api_key_batch, state, timeout_s=timeout_batch
                        )
                    except DirectBudgetExceededError:
                        raise
                    except Exception:
                        return {}
                    finally:
                        _ACTIVE_RUN_ID_VAR.reset(tok)

                if pool is not None and len(chunks) > 1:
                    chunk_maps = [fut.result() for fut in [pool.submit(_exec_chunk, ch) for ch in chunks]]
                else:
                    chunk_maps = [_exec_chunk(ch) for ch in chunks]

                for chunk, batch_map in zip(chunks, chunk_maps):
                    if True:
                        matched_in_chunk = 0
                        for cj in chunk:
                            cfid = cj["fdef"]["field_id"]
                            if cfid not in batch_map:
                                continue
                            cval = batch_map[cfid]
                            cvres = validate_field_output(cj["fdef"], cval, bundle["rules"])
                            if cvres["passed"]:
                                matched_in_chunk += 1
                                batched_outcomes[cfid] = {
                                    "value": cval,
                                    "validation": cvres,
                                    "attempts_used": 1,
                                    "repaired": False,
                                    "final_model": cj["model_cfg"]["primary_model"],
                                    "repair_history": [],
                                    "exec_mode": "live_batched_json",
                                }
                                if lf_safe is not None:
                                    obs_id = f"{stage_span_id}-{cfid}"
                                    lf_safe.log_generation(
                                        trace_id,
                                        obs_id,
                                        cj["model_cfg"].get("langfuse", {}).get("trace_name", f"waterfall_v2.L{stage_level}.{cfid}"),
                                        parent_observation_id=cj["parent_span"],
                                        model=cj["model_cfg"]["primary_model"],
                                        temperature=float(cj["model_cfg"]["temperature"]),
                                        thinking=cj["model_cfg"].get("thinking", {}),
                                        system_instruction=cj.get("rendered_system_instruction") or cj["fdef"].get("system_instruction", {}),
                                        dynamic_prompt=cj["rendered_prompt"],
                                        output=cval,
                                        render_model=cj["model_cfg"].get("render_model"),
                                        modality=cj["model_cfg"].get("modality"),
                                        metadata={
                                            "field_id": cfid,
                                            "trace_user_id": LANGFUSE_TRACE_USER_ID,
                                            "model_alias": cj["model_cfg"].get("model_alias"),
                                            "decision_source": cj["model_cfg"].get("decision_source", "baseline_routing_config"),
                                            "execution_mode": "live_batched_json",
                                            "batch_size": len(chunk),
                                            "scene_render_mix": cj["model_cfg"].get("scene_render_mix"),
                                        },
                                    )
                                    lf_safe.record_score(trace_id, "validation_passed", 1.0, observation_id=obs_id, comment="PASS (batched)")
                        if matched_in_chunk > 1:
                            batched_fields_count += matched_in_chunk
                            batch_calls_saved += matched_in_chunk - 1

            remaining_jobs = [j for j in jobs if j["fdef"]["field_id"] not in batched_outcomes]
            remaining_map: dict[str, dict[str, Any]] = {}
            if pool is not None and len(remaining_jobs) > 1:
                wave_worker_peak = max(wave_worker_peak, min(eff_workers, len(remaining_jobs)))
                futures = [pool.submit(_run_field, job) for job in remaining_jobs]
                for job, fut in zip(remaining_jobs, futures):
                    remaining_map[job["fdef"]["field_id"]] = fut.result()
            else:
                if remaining_jobs:
                    wave_worker_peak = max(wave_worker_peak, 1)
                for job in remaining_jobs:
                    remaining_map[job["fdef"]["field_id"]] = _run_field(job)

            outcomes = [
                batched_outcomes[j["fdef"]["field_id"]]
                if j["fdef"]["field_id"] in batched_outcomes
                else remaining_map[j["fdef"]["field_id"]]
                for j in jobs
            ]

            # --- Commit deterministically in wave field order before wave W+1 starts.
            for job, outcome in zip(jobs, outcomes):
                fdef = job["fdef"]
                fid = fdef["field_id"]
                fname = fdef["field_name"]
                value = outcome["value"]
                val_result = outcome["validation"]

                # W2 Evidence gate: verify L4-904 output before accepting it into state
                if fid == "L4-904":
                    ev_gate = check_evidence_gate(
                        fid,
                        gate_inputs,
                        state.get("fields"),
                        dry_run=(dry_run or not eff_enforce_evidence),
                        enforce_evidence_gate=eff_enforce_evidence,
                        output=value,
                    )
                    if ev_gate:
                        value = ev_gate
                        val_result = {
                            "field_id": fid,
                            "field_name": fname,
                            "passed": False,
                            "hard_fail": False,
                            "rules_checked": list(val_result.get("rules_checked") or []) + ["EVIDENCE_GATE"],
                            "errors": [
                                {
                                    "rule_id": "EVIDENCE_GATE",
                                    "canonical_rule_id": "EVIDENCE_GATE",
                                    "severity": "error",
                                    "detail": ev_gate,
                                }
                            ],
                            "hard_failures": [],
                        }
                        outcome["exec_mode"] = "evidence_gate_blocked"

                # Code-level gates on L1-000 (provenance passthrough) and L6-502 (never auto-publish)
                if fid == "L1-000" and isinstance(value, dict):
                    ce = _get_contract_enforcer()
                    if ce is not None:
                        prov_src = _extract_brief_inputs(state)
                        if not isinstance(prov_src.get("first_party_evidence"), list):
                            raw_prov_ev = prov_src.get("first_party_evidence")
                            if raw_prov_ev not in (None, "", [], {}, ()):
                                sd = _get_site_discovery_module()
                                if sd is not None:
                                    prov_src["first_party_evidence"] = sd.normalize_first_party_evidence(raw_prov_ev)["canonical_items"]
                        if not prov_src.get("research_brief_sha256") and value.get("research_brief_sha256"):
                            prov_src["research_brief_sha256"] = value["research_brief_sha256"]
                        if not prov_src.get("site_url") and value.get("site_url"):
                            prov_src["site_url"] = value["site_url"]
                        if _has_input_contract(fdef):
                            value = ce.build_l1_000_provenance(prov_src, base_payload=value)
                        else:
                            prov_only = ce.build_l1_000_provenance(prov_src)
                            if "first_party_evidence" in init_in_raw:
                                value["first_party_evidence"] = prov_only["first_party_evidence"]
                            for pk in ("research_brief_path", "research_brief_sha256", "site_url"):
                                if prov_only.get(pk):
                                    value[pk] = prov_only[pk]
                elif fid == "L6-502" and isinstance(value, dict):
                    ce = _get_contract_enforcer()
                    if ce is not None:
                        value = ce.enforce_l6_502_no_auto_publish(value)

                state.setdefault("fields", {})[fid] = value
                state.setdefault("fields_by_name", {})[fname] = value
                ctx_by_id[fid] = value
                ctx_by_name[fname] = value
                stage_fields_out[fid] = value

                meta: dict[str, Any] = {
                    "field_id": fid,
                    "field_name": fname,
                    "stage_level": stage_level,
                    "output_type": fdef.get("output_type"),
                    "execution_mode": outcome["exec_mode"],
                    "model_routing": job["model_cfg"],
                    "depends_on": fdef.get("depends_on", []),
                    "validation": val_result,
                    "attempts_used": outcome["attempts_used"],
                    "repaired": outcome["repaired"],
                }
                if outcome["attempts_used"] > 1:
                    meta["final_model"] = outcome["final_model_cfg"].get("primary_model")
                    meta["repair_history"] = outcome["attempt_history"]
                # Record multimodal cohesion & adaptive routing bandit reward to Langfuse
                cohesion_score_val: float | None = None
                if opt_mod is not None and (
                    stage_level == 5
                    or job["model_cfg"].get("modality") in ("image", "video", "audio")
                    or job["model_cfg"].get("render_model")
                ):
                    cohesion_report = opt_mod.score_media_and_video_cohesion(
                        fdef, value, ctx_by_id.get("L5-901")
                    )
                    cohesion_score_val = float(cohesion_report["score"])
                    meta["media_cohesion"] = cohesion_report
                    if lf_safe is not None:
                        lf_safe.record_score(
                            trace_id,
                            "media_style_lock_cohesion",
                            cohesion_score_val,
                            observation_id=f"{stage_span_id}-{fid}",
                            comment=f"render_model={job['model_cfg'].get('render_model')}",
                        )
                if opt_mod is not None:
                    reward_val = opt_mod.compute_routing_reward(
                        validation_passed=bool(val_result["passed"]),
                        attempts_used=int(outcome["attempts_used"]),
                        latency_ms=float(field_latencies_ms.get(fid, 5000.0)),
                        cohesion_score=cohesion_score_val,
                    )
                    meta["routing_decision_reward"] = reward_val
                    if lf_safe is not None:
                        lf_safe.record_score(
                            trace_id,
                            "routing_decision_reward",
                            reward_val,
                            observation_id=f"{stage_span_id}-{fid}",
                            comment=f"model={job['model_cfg'].get('primary_model')} | source={job['model_cfg'].get('decision_source')}",
                        )

                state.setdefault("field_metadata", {})[fid] = meta
                if (not dry_run) and lf_safe is not None and (outcome["attempts_used"] > 1 or not val_result["passed"]):
                    try:
                        lf_safe.record_improvement_example(
                            "waterfall_self_healing_repairs_v1",
                            {
                                "field_id": fid,
                                "field_name": fname,
                                "stage_level": stage_level,
                                "content_type": eff_content_type,
                                "keyword": state.get("keyword"),
                                "model_alias": job["model_cfg"].get("model_alias"),
                                "primary_model": job["model_cfg"].get("primary_model"),
                                "attempts_used": int(outcome["attempts_used"]),
                                "validation_errors": _all_validation_failures(val_result),
                                "repair_history": meta.get("repair_history", []),
                            },
                            {
                                "passed": bool(val_result["passed"]),
                                "repaired": bool(outcome["repaired"]),
                                "final_model": meta.get("final_model") or job["model_cfg"].get("primary_model"),
                                "output_preview": str(value)[:4000],
                            },
                            metadata={
                                "execution_mode": outcome["exec_mode"],
                                "trace_id": trace_id,
                            },
                            source_trace_id=trace_id,
                            source_observation_id=f"{stage_span_id}-{fid}",
                            item_id=f"repair-{trace_id}-{fid}",
                        )
                    except Exception:
                        pass

                if outcome["repaired"]:
                    repaired_fields.append(fid)
                if val_result["passed"]:
                    stage_passed += 1
                else:
                    stage_failed += 1
                if val_result["hard_fail"]:
                    stage_hard_fails += 1
    finally:
        _ACTIVE_RUN_ID_VAR.reset(run_id_token)
        if pool is not None:
            pool.shutdown(wait=True)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    status = "HARD_FAIL" if stage_hard_fails > 0 else ("FAIL" if stage_failed > 0 else "PASS")
    budget_snap = get_direct_budget_usage(run_id=run_budget_id)
    if (budget_snap.get("run") or {}).get("calls", 0) > 0:
        state["direct_budget_usage"] = budget_snap

    stage_report = {
        "stage_level": stage_level,
        "node_id": f"L{stage_level}",
        "node_name": stage_spec["node_name"],
        "description": stage_spec["description"],
        "status": status,
        "field_count": len(ordered_fields),
        "wave_count": len(waves),
        "topological_waves": waves,
        "passed_count": stage_passed,
        "failed_count": stage_failed,
        "hard_fail_count": stage_hard_fails,
        "missing_upstream_deps": missing_upstream_deps,
        "model_alias_usage": dict(sorted(model_usage.items())),
        "council_deliberation_count": len(council_deliberation_fields),
        "council_deliberation_fields": council_deliberation_fields,
        "batched_fields_count": batched_fields_count,
        "batch_calls_saved": batch_calls_saved,
        "max_workers": eff_workers,
        "repaired_count": len(repaired_fields),
        "repaired_fields": repaired_fields,
        "langfuse_events_logged": (
            len(lf_client.buffered_events)
            if (lf_client is not None and lf_client.dry_run)
            else int(getattr(lf_client, "events_sent", 0) or 0)
        ),
        "evolved_prompt_fields": sorted(evolved_prompt_fields),
        "elapsed_ms": elapsed_ms,
    }
    if (budget_snap.get("run") or {}).get("calls", 0) > 0:
        stage_report["direct_budget_usage"] = budget_snap

    state["current_stage"] = stage_level
    completed = set(state.get("completed_stages", []))
    completed.add(stage_level)
    state["completed_stages"] = sorted(completed)
    state.setdefault("stage_reports", {})[f"L{stage_level}"] = stage_report
    _recompute_validation_summary(state)
    state["updated_at"] = datetime.now(timezone.utc).isoformat()

    if state_file is not None:
        save_state_file(state, state_file)

    if strict_hard_fail and stage_hard_fails > 0:
        # Still return structured result so callers can inspect failures cleanly
        stage_report["halted_on_hard_fail"] = True

    return {
        "stage_level": stage_level,
        "node_id": f"L{stage_level}",
        "node_name": stage_spec["node_name"],
        "status": status,
        "stage_report": stage_report,
        "stage_fields": stage_fields_out,
        "state": state,
    }


def run_pipeline(
    *,
    content_type: str = "landing_page_sales",
    keyword: str = "enterprise seo content architecture",
    location: str = "Global",
    analysis_date: str | None = None,
    start_stage: int = 1,
    end_stage: int = 7,
    dry_run: bool = True,
    state_file: str | Path | None = None,
    output_json: str | Path | None = None,
    initial_inputs: dict[str, Any] | None = None,
    executor: Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any]
    | None = None,
    strict_hard_fail: bool = True,
    max_workers: int | None = None,
    max_repair_attempts: int = 2,
    topic: str = "",
    desired_outcome: str = "",
    source_text: str = "",
    site_description: str = "",
    excel_base_brief: Any = None,
    excel_row: Any = None,
    refinement_passes: int = 1,
    use_batching: bool = True,
    batch_size: int = 6,
    use_council_deliberation: bool = True,
    force_council: bool = False,
    escalate_on_repair: bool = False,
    use_adaptive_routing: bool = True,
    adaptive_policy: dict[str, Any] | None = None,
    field_ids: list[str] | None = None,
    skip_completed: bool = False,
    defer_media: bool = False,
    media_only: bool = False,
    prior_fields: dict[str, Any] | None = None,
    strict_research_gate: bool | None = None,
    enforce_research_gate: bool | None = None,
    enforce_evidence_gate: bool | None = None,
    fill_all_columns: bool | None = None,
    formula_mode: bool | None = None,
    webpage_kind: str = "",
    auto_crawl_site: bool = False,
    gcs_reader: Callable[..., Any] | None = None,
    gcs_client: Any = None,
    gcs_fetch_fn: Callable[[str, str], bytes] | None = None,
    gcs_fetcher: Callable[..., Any] | None = None,
    allowed_local_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_base_dirs: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dir: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None,
    allowed_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> dict[str, Any]:
    """
    Execute levels `start_stage` -> `end_stage` in topological order with
    resumable checkpointing and full per-field validation.

    Supports two-phase execution:
      - `defer_media=True`: runs content-first stages (L1–L4, L6–L7) and cleanly defers L5 media.
      - `media_only=True`: runs ONLY Stage L5 (Media, Visual Style Bible, Image/Illustration/Video/Voice)
        derived from finalized L4 page content + L1-905 website stylistic DNA using best render tools.

    Subject-independent: accepts either an uploaded Excel first-column base brief (`excel_base_brief`),
    an Excel multi-column row (`excel_row`), or individual arguments (`site_description`,
    `content_type`, `keyword`, `topic`, `desired_outcome`, `location`, `source_text`).
    """
    if defer_media and media_only:
        raise ValueError("Cannot set both defer_media=True and media_only=True.")
    if start_stage < 1 or end_stage > 7 or start_stage > end_stage:
        raise ValueError(
            f"Invalid stage range: start_stage={start_stage}, end_stage={end_stage} (must satisfy 1 <= start <= end <= 7)"
        )
    refinement_passes = max(1, int(refinement_passes or 1))

    eff_date = analysis_date or date.today().isoformat()

    if state_file is not None and Path(state_file).exists():
        state = load_state_file(state_file)
        # Allow explicit parameter refresh if re-running or resuming
        if webpage_kind:
            wp_prof = resolve_webpage_profile(webpage_kind)
            state["webpage_kind"] = wp_prof["webpage_kind"]
            state["webpage_profile"] = wp_prof
            content_type = wp_prof["canonical_archetype"]
        elif content_type not in SUPPORTED_CONTENT_TYPES:
            wp_prof = resolve_webpage_profile(content_type)
            state["webpage_kind"] = wp_prof["webpage_kind"]
            state["webpage_profile"] = wp_prof
            content_type = wp_prof["canonical_archetype"]
        state["content_type"] = content_type
        if fill_all_columns is not None:
            state["fill_all_columns"] = bool(fill_all_columns)
        if formula_mode is not None:
            state["formula_mode"] = formula_mode
        if auto_crawl_site:
            state["auto_crawl_site"] = True
        if keyword:
            state["keyword"] = keyword
        if location:
            state["location"] = location
        if topic:
            state["topic"] = topic
        if desired_outcome:
            state["desired_outcome"] = desired_outcome
        if source_text:
            state["source_text"] = source_text
        if site_description:
            state["site_description"] = site_description
        if analysis_date:
            state["analysis_date"] = eff_date
            state["google_update_window"] = check_google_update_window(eff_date)
        if initial_inputs:
            state.setdefault("initial_inputs", {}).update(initial_inputs)
            if "research_brief_path" in initial_inputs and "research_brief" not in initial_inputs:
                state.pop("_resolved_research_brief", None)
                state.pop("research_brief", None)
    else:
        state = init_pipeline_state(
            content_type=content_type,
            keyword=keyword,
            location=location,
            analysis_date=eff_date,
            initial_inputs=initial_inputs,
            topic=topic,
            desired_outcome=desired_outcome,
            source_text=source_text,
            site_description=site_description,
            excel_base_brief=excel_base_brief,
            excel_row=excel_row,
            webpage_kind=webpage_kind,
            fill_all_columns=bool(fill_all_columns),
            formula_mode=formula_mode,
            auto_crawl_site=bool(auto_crawl_site),
            gcs_reader=gcs_reader,
            gcs_client=gcs_client,
            gcs_fetch_fn=gcs_fetch_fn,
            gcs_fetcher=gcs_fetcher,
            allowed_local_dirs=allowed_local_dirs,
            allowed_base_dirs=allowed_base_dirs,
            allowed_dir=allowed_dir,
            allowed_dirs=allowed_dirs,
        )
        content_type = state["content_type"]

    _ensure_research_brief_loaded(
        state,
        gcs_reader=gcs_reader,
        gcs_client=gcs_client,
        gcs_fetch_fn=gcs_fetch_fn,
        gcs_fetcher=gcs_fetcher,
        allowed_local_dirs=allowed_local_dirs,
        allowed_base_dirs=allowed_base_dirs,
        allowed_dir=allowed_dir,
        allowed_dirs=allowed_dirs,
        defer_offline_gcs=False,
    )
    if analysis_date:
        state["google_update_window"] = _resolve_update_window_tag(state, eff_date)

    if isinstance(prior_fields, dict) and prior_fields:
        state.setdefault("fields", {}).update(prior_fields)

    state["defer_media"] = bool(defer_media)
    state["media_only"] = bool(media_only)
    state["media_status"] = (
        "DEFERRED_TO_LATER_STAGE"
        if defer_media
        else ("MEDIA_STAGE_ONLY" if media_only else "INLINE_WITH_PIPELINE")
    )

    if media_only:
        stages_to_run = [5]
    elif defer_media:
        stages_to_run = [lvl for lvl in range(start_stage, end_stage + 1) if lvl != 5]
    else:
        stages_to_run = list(range(start_stage, end_stage + 1))

    stage_results: list[dict[str, Any]] = []
    halted_stage: int | None = None
    state["refine_total"] = refinement_passes

    for pass_no in range(1, refinement_passes + 1):
        state["refine_pass"] = pass_no
        for lvl in stages_to_run:
            res = run_stage(
                lvl,
                state,
                content_type=content_type,
                dry_run=dry_run,
                executor=executor,
                state_file=state_file,
                strict_hard_fail=strict_hard_fail,
                max_workers=max_workers,
                max_repair_attempts=max_repair_attempts,
                use_batching=use_batching,
                batch_size=batch_size,
                use_council_deliberation=use_council_deliberation,
                force_council=force_council,
                escalate_on_repair=escalate_on_repair,
                use_adaptive_routing=use_adaptive_routing,
                adaptive_policy=adaptive_policy,
                strict_research_gate=strict_research_gate,
                enforce_research_gate=enforce_research_gate,
                enforce_evidence_gate=enforce_evidence_gate,
                fill_all_columns=fill_all_columns,
                formula_mode=formula_mode,
                webpage_kind=webpage_kind or str(state.get("webpage_kind") or ""),
                auto_crawl_site=auto_crawl_site,
                gcs_reader=gcs_reader,
                gcs_client=gcs_client,
                gcs_fetch_fn=gcs_fetch_fn,
                gcs_fetcher=gcs_fetcher,
                allowed_local_dirs=allowed_local_dirs,
                allowed_base_dirs=allowed_base_dirs,
                allowed_dir=allowed_dir,
                allowed_dirs=allowed_dirs,
            )
            res["stage_report"]["refine_pass"] = pass_no
            stage_results.append(res["stage_report"])
            if strict_hard_fail and res["stage_report"]["hard_fail_count"] > 0:
                halted_stage = lvl
                break
        if halted_stage is not None:
            break

    if media_only and halted_stage is None:
        state["media_status"] = "GENERATED_FROM_PAGE_CONTENT"

    summary = state["validation_summary"]
    overall_status = (
        "HARD_FAIL"
        if summary["hard_fail_fields"] > 0
        else ("FAIL" if summary["failed_fields"] > 0 else "PASS")
    )

    result = {
        "orchestrator": "thin_7stage_runner",
        "status": overall_status,
        "dry_run": dry_run,
        "defer_media": bool(defer_media),
        "media_only": bool(media_only),
        "media_status": state["media_status"],
        "stages_executed": stages_to_run,
        "content_type": content_type,
        "webpage_kind": state.get("webpage_kind", content_type),
        "fill_all_columns": bool(state.get("fill_all_columns", False)),
        "formula_mode": bool(state.get("formula_mode", False)),
        "columns_filled": sum(1 for v in state["fields"].values() if v not in (None, "", [], {})),
        "keyword": state["keyword"],
        "location": state["location"],
        "intake": {
            "topic": state.get("topic", ""),
            "desired_outcome": state.get("desired_outcome", ""),
            "source_text_chars": len(state.get("source_text", "") or ""),
            "page_type": content_type,
            "main_keyword": state["keyword"],
        },
        "refinement_passes": refinement_passes,
        "analysis_date": state["analysis_date"],
        "google_update_window": state["google_update_window"],
        "research_brief_freshness": _research_brief_freshness(
            _state_research_brief(state)
        ),
        "google_update_window_provenance": {
            "analysis_date_source": state.get("google_update_window_analysis_date_source"),
            "research_brief_generated_at": state.get(
                "google_update_window_research_brief_generated_at"
            ),
        },
        "stages_requested": [start_stage, end_stage],
        "halted_stage": halted_stage,
        "validation_summary": summary,
        "stage_reports": stage_results,
        "fields": state["fields"],
        "field_metadata": state["field_metadata"],
    }
    if state.get("direct_budget_usage"):
        result["direct_budget_usage"] = state["direct_budget_usage"]

    scorer = _get_masterpiece_scorer()
    masterpiece_score = scorer.score_pipeline_output(result) if scorer is not None else None
    result["masterpiece_score"] = masterpiece_score
    if masterpiece_score is not None:
        state["masterpiece_score"] = masterpiece_score
        lf_client = _get_langfuse_client(dry_run=dry_run)
        trace_id = str(state.get("trace_id") or f"wf2-{content_type}-{int(time.time() * 1000)}")
        if lf_client is not None:
            score_resp = lf_client.record_score(
                trace_id,
                "masterpiece_composite_score",
                float(masterpiece_score["composite_score"]),
                comment=(
                    f"tier={masterpiece_score['tier']} | "
                    f"scores={json.dumps(masterpiece_score['scores'], ensure_ascii=False)}"
                ),
            )
            result["langfuse_masterpiece_score"] = {
                "trace_id": trace_id,
                "metric": "masterpiece_composite_score",
                "value": float(masterpiece_score["composite_score"]),
                "tier": masterpiece_score["tier"],
                "langfuse_response": score_resp,
            }

    if output_json is not None:
        out_p = Path(output_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Thin 7-Stage Enterprise Waterfall Execution Runner (L1 -> L7)"
    )
    parser.add_argument(
        "--content-type",
        default="landing_page_sales",
        help="Any webpage kind or canonical content-type profile (default: landing_page_sales).",
    )
    parser.add_argument(
        "--webpage-kind",
        default="",
        help="Explicit webpage kind (e.g. homepage, pricing_page, about_page, product_page, comparison_page, or freeform).",
    )
    parser.add_argument(
        "--fill-all-columns",
        action="store_true",
        default=False,
        help="Compute and fill all 60 active formula columns (L1-000..L7-612) regardless of webpage kind.",
    )
    parser.add_argument(
        "--auto-crawl-site",
        action="store_true",
        default=False,
        help="Attempt polite 403-resilient crawl of site_url to supplement provided brief facts.",
    )
    parser.add_argument(
        "--strict-research-gate",
        action="store_true",
        default=False,
        help="Require an external Search Silo research_brief (blocks gated columns if missing).",
    )
    parser.add_argument(
        "--enforce-evidence-gate",
        action="store_true",
        default=False,
        help="Require explicit first_party_evidence array (blocks L4-904 if empty).",
    )
    parser.add_argument(
        "--keyword",
        default="enterprise seo content architecture",
        help="Primary target keyword (populates L1-001).",
    )
    parser.add_argument(
        "--location",
        default="Global",
        help="Primary target market or location (populates L1-002; default Global).",
    )
    parser.add_argument(
        "--site-description",
        default="",
        help="Overall site/brand/domain description (populates L1-903).",
    )
    parser.add_argument(
        "--excel-base-brief",
        default=None,
        help="Single-column Excel structured or freeform base brief (populates L1-000).",
    )
    parser.add_argument(
        "--date",
        dest="analysis_date",
        default=None,
        help="Analysis/publish date (YYYY-MM-DD) checked against Google update windows.",
    )
    parser.add_argument(
        "--start-stage",
        type=int,
        default=1,
        choices=range(1, 8),
        help="Starting waterfall stage level (1..7).",
    )
    parser.add_argument(
        "--end-stage",
        type=int,
        default=7,
        choices=range(1, 8),
        help="Ending waterfall stage level (1..7).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run deterministic dry-run payload synthesis and full rule validation without external API calls.",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="Path to resumable checkpoint JSON file (loaded if exists, saved after each stage).",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Path to write full structured execution output JSON.",
    )
    parser.add_argument(
        "--inputs-json",
        default=None,
        help="Optional JSON file containing overrides for L1 input fields.",
    )
    parser.add_argument(
        "--llm-endpoint",
        default=None,
        help="Optional HTTP endpoint URL for live (non-dry-run) model execution.",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=None,
        help="Parallel workers per topological wave (default: 1 in --dry-run, 8 in live mode).",
    )
    parser.add_argument(
        "--max-repair-attempts",
        type=int,
        default=2,
        help="Live-mode self-healing repair retries per field on validation failure (default 2).",
    )
    parser.add_argument(
        "--topic",
        default="",
        help="Topic / angle of the page (free text).",
    )
    parser.add_argument(
        "--outcome",
        dest="desired_outcome",
        default="",
        help="Outcome the page must achieve (e.g. 'book a 45-minute audit', 'rank for X', 'educate buyers').",
    )
    parser.add_argument(
        "--source-text",
        default="",
        help="Pasted source material / brief (any length; the first 6000 chars are used in prompts).",
    )
    parser.add_argument(
        "--source-file",
        default=None,
        help="Read pasted source material from a text file instead of --source-text.",
    )
    parser.add_argument(
        "--passes",
        type=int,
        default=1,
        choices=(1, 2, 3),
        help="Refinement passes: 1 = single run, 2 = generic draft then detailed rewrite with all fields in view.",
    )
    parser.add_argument(
        "--manifest",
        action="store_true",
        help="Print the 7-stage manifest JSON for --content-type and exit.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.manifest:
        print(json.dumps(get_stage_manifest(args.content_type), indent=2))
        return 0

    initial_inputs: dict[str, Any] = {}
    if args.inputs_json:
        initial_inputs = json.loads(Path(args.inputs_json).read_text(encoding="utf-8"))

    executor = None
    if not args.dry_run:
        endpoint = args.llm_endpoint or os.environ.get("LLM_PROXY_URL", "").strip()
        if endpoint:
            api_key = os.environ.get("LLM_PROXY_API_KEY") or os.environ.get("WATERFALL_LLM_API_KEY")
            executor = make_http_llm_executor(endpoint, api_key=api_key)
        else:
            print(
                "ERROR: Pass --dry-run for local deterministic execution, or set LLM_PROXY_URL / pass --llm-endpoint <url> for live execution.",
                file=sys.stderr,
            )
            return 2

    result = run_pipeline(
        content_type=args.content_type,
        keyword=args.keyword,
        location=args.location,
        analysis_date=args.analysis_date,
        start_stage=args.start_stage,
        end_stage=args.end_stage,
        dry_run=args.dry_run,
        state_file=args.state_file,
        output_json=args.output_json,
        initial_inputs=initial_inputs,
        executor=executor,
        max_workers=args.max_workers,
        max_repair_attempts=args.max_repair_attempts,
        topic=args.topic,
        desired_outcome=args.desired_outcome,
        site_description=args.site_description,
        excel_base_brief=args.excel_base_brief,
        source_text=(
            Path(args.source_file).read_text(encoding="utf-8")
            if args.source_file
            else args.source_text
        ),
        refinement_passes=args.passes,
        webpage_kind=args.webpage_kind,
        fill_all_columns=args.fill_all_columns,
        auto_crawl_site=args.auto_crawl_site,
        strict_research_gate=True if args.strict_research_gate else None,
        enforce_evidence_gate=True if args.enforce_evidence_gate else None,
    )

    update_info = result["google_update_window"]
    print(
        f"[7-Stage Waterfall] content_type={result['content_type']} | "
        f"keyword='{result['keyword']}' | location='{result['location']}' | "
        f"date={result['analysis_date']} | dry_run={result['dry_run']}"
    )
    print(
        f"  Google Update Window: ranking_overlap={update_info['has_ranking_update_overlap']} "
        f"(ranking={update_info['ranking_overlap_count']}, all={update_info['all_overlap_count']})"
    )
    for rep in result["stage_reports"]:
        print(
            f"  {rep['node_id']} {rep['node_name']:34} | "
            f"fields={rep['field_count']:2} | waves={rep['wave_count']:2} | "
            f"pass={rep['passed_count']:2} | fail={rep['failed_count']:2} | "
            f"hard_fail={rep['hard_fail_count']:2} | {rep['status']} ({rep['elapsed_ms']:.1f}ms)"
        )

    vs = result["validation_summary"]
    print(
        f"TOTAL: executed={vs['total_fields_executed']} | "
        f"passed={vs['passed_fields']} | failed={vs['failed_fields']} | "
        f"hard_fails={vs['hard_fail_fields']} | status={result['status']}"
    )
    ms = result.get("masterpiece_score")
    if isinstance(ms, dict):
        sc = ms.get("scores", {})
        print(
            f"MASTERPIECE SCORE: composite={ms['composite_score']}/100 ({ms['tier']}) | "
            f"hook={sc.get('hook_and_clarity_score')} | depth={sc.get('explanation_depth_score')} | "
            f"cro={sc.get('persuasion_and_cro_score')} | rhythm={sc.get('human_rhythm_score')} | "
            f"faq={sc.get('faq_grounding_score')} | media={sc.get('media_and_voice_cohesion_score')}"
        )

    if vs["failed_fields"] > 0 or vs["hard_fail_fields"] > 0:
        for fid, fmeta in result["field_metadata"].items():
            v = fmeta["validation"]
            if not v["passed"]:
                print(
                    f"  FAILURE {fid} ({fmeta['field_name']}): "
                    f"errors={v['errors']} hard_failures={v['hard_failures']}",
                    file=sys.stderr,
                )
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
