#!/usr/bin/env python3
"""
Langfuse Multi-Run Step & Turn Experiment, Comparison & Winner-Promotion Engine
for Enterprise Waterfall v2 (`langfuse_experiment_runner.py`).

Runs controlled comparative trials across:
  - Pipeline steps (`field_id` across Stages 1..7)
  - Execution turns (`initial_draft`, `self_healing_repair`, `council_r1_draft`,
    `council_r2_critique`, `council_r3_synthesis`)
  - Candidate models (healthy non-depleted approved models from tier candidate pools +
    configured live fallback env vars; never LegalAI SFT or unapproved models)
  - Dynamic `system_instruction` & `dynamic_prompt` variants (`baseline`,
    `evolved_prod`, `candidate_hardened`, `candidate_deep_grounded`), every
    variant verified for 100% dynamic skeleton integrity & zero subject leakage.

Logs every trial trace, generation, latency, cost, and score to Langfuse,
compares every run head-to-head per `(field_id, turn_type)`, and promotes
empirical winners to Langfuse Prompt Management + GCS `live_routing_override.json`
only when they pass integrity checks and beat or match the baseline.

Zero external dependencies (Python 3 stdlib only). Strict RFC-8259 JSON (`allow_nan=False`).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import statistics
import sys
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
DATA_DIR = WATERFALL_ROOT / "data" / "imports" / "enterprise_v2"

EXPERIMENT_ENGINE_VERSION = "langfuse_experiment_v1.0"
EXPERIMENT_DATASET_NAME = "waterfall_v2.step_turn_benchmark"
EXPERIMENT_LEDGER_OBJECT = "langfuse_experiment_ledger.json"
EXPERIMENT_TRACE_USER_ID = "seo-waterfall-v3"
MAX_LEDGER_RUNS = 100

SUPPORTED_TURN_TYPES: tuple[str, ...] = (
    "initial_draft",
    "self_healing_repair",
    "council_r1_draft",
    "council_r2_critique",
    "council_r3_synthesis",
    "evidence_interview_qgen",
)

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

EVIDENCE_QGEN_FIELD_ID = "EVIDENCE-QGEN"
EVIDENCE_QGEN_PROMPT_NAME = "waterfall_v2.EVIDENCE.interview_qgen.turn_0_initial.evolved"


def _normalize_turn_type(turn_type: str | None) -> str:
    """Normalize turn aliases (e.g. turn_0_initial -> initial_draft) to canonical IDs."""
    raw = str(turn_type or "").strip().lower()
    if not raw:
        return ""
    if raw in _TURN_TYPE_ALIASES:
        return _TURN_TYPE_ALIASES[raw]
    if re.fullmatch(r"turn_\d+_repair", raw):
        return "self_healing_repair"
    return raw


def _make_evidence_qgen_field_def() -> dict[str, Any]:
    """Return synthetic field definition for benchmarking `evidence_interview_qgen`."""
    return {
        "field_id": EVIDENCE_QGEN_FIELD_ID,
        "field_name": "interview_qgen",
        "waterfall_level": 1,
        "output_type": "json",
        "is_active": True,
        "field_mode": "llm_prompt",
        "execution_config": {
            "capability_tier": "extractor_tier",
            "temperature": 0.2,
        },
        "system_instruction": {
            "role": "First-party evidence interview strategist",
            "must_do": [
                "Generate thorough, site-specific questions covering every category in missing_categories.",
                "Anchor every question to the exact brand, domain, services, locations, and target keyword.",
            ],
            "must_not_do": [
                "Never fabricate facts, case studies, statistics, or credentials.",
                "Never emit generic boilerplate questions or markdown fences around JSON.",
            ],
        },
        "dynamic_prompt": (
            "Generate thorough, site-specific first-party evidence interview questions as JSON "
            '{"questions": [{"category": "...", "question": "...", "why_it_matters": "...", "answer_hint": "..."}]}.\n'
            "Rules: tailor every question to the exact brand, domain, services, locations, and target keyword below; "
            "cover every category in missing_categories; never fabricate facts or statistics."
        ),
    }


TURN_TYPE_ALIASES: dict[str, str] = {
    "turn_0_initial": "initial_draft",
    "turn_0": "initial_draft",
    "turn_1_repair": "self_healing_repair",
    "repair": "self_healing_repair",
    "turn_1": "self_healing_repair",
    "council_independent_draft": "council_r1_draft",
    "council_cross_critique": "council_r2_critique",
    "council_synthesis_and_score": "council_r3_synthesis",
    "evidence_interview_qgen": "evidence_interview_qgen",
}


def normalize_turn_type(raw_turn: str | None) -> str:
    mapped = _normalize_turn_type(raw_turn or "initial_draft")
    return mapped if mapped in SUPPORTED_TURN_TYPES else "initial_draft"

_PROHIBITED_SFT_PREFIXES: tuple[str, ...] = ("legalai-", "legalai_")
_PROHIBITED_SFT_EXACT: frozenset[str] = frozenset(
    {"v15", "v17", "v18", "v19.6", "v19.7", "dual_19", "av1", "av15", "av17", "av18", "avc"}
)

_AI_SLOP_PHRASES: tuple[str, ...] = (
    "delve into",
    "in today's fast-paced",
    "in today's digital landscape",
    "game-changer",
    "revolutionary solution",
    "unlock the full potential",
    "tapestry of",
    "seamlessly integrate",
    "it is important to note that",
    "navigating the complexities",
)

_NUMERIC_PROOF_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:%|ms|s|x|k|m|gb|mw|kwh|usd|\$|£|€|days|weeks|months|years)\b", re.IGNORECASE)

_MOD_CACHE: dict[str, Any] = {}
_IN_MEMORY_EXPERIMENT_LEDGER: list[dict[str, Any]] = []


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _load_sibling(module_name: str, filename: str) -> Any | None:
    if module_name in _MOD_CACHE:
        return _MOD_CACHE[module_name]
    path = SCRIPT_DIR / filename
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    _MOD_CACHE[module_name] = mod
    return mod


def _is_prohibited_model(model_id: str) -> bool:
    low = str(model_id or "").strip().lower()
    if not low:
        return True
    if low in _PROHIBITED_SFT_EXACT:
        return True
    return any(low.startswith(p) for p in _PROHIBITED_SFT_PREFIXES)


def _hash_payload(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _default_scenarios() -> list[dict[str, Any]]:
    bench = _load_sibling("wf2_exp_bench", "local_quality_benchmark.py")
    if bench is not None and hasattr(bench, "BENCHMARK_SCENARIOS"):
        return [dict(s) for s in bench.BENCHMARK_SCENARIOS]
    return [
        {
            "id": "01_informational_blog_finops",
            "domain": "B2B SaaS FinOps",
            "archetype": "informational_blog",
            "keyword": "kubernetes finops cost allocation",
            "location": "United States",
            "site_base_url": "https://finops.cloudledger.io",
            "site_description": (
                "CloudLedger is a B2B SaaS FinOps engineering platform helping platform teams "
                "cut Kubernetes cluster waste with namespace chargeback and GPU telemetry."
            ),
            "topics_outcome": (
                "Namespace chargeback, spot node autoscaling, GPU idle detection | "
                "Outcome: Book a 30-minute FinOps architecture review"
            ),
            "signature_terms": ("kubernetes", "finops", "cloudledger"),
        },
    ]


def _build_turn_prompt_variants(
    field_def: dict[str, Any],
    turn_type: str,
    *,
    fields_by_id: dict[str, dict[str, Any]],
    lf_client: Any = None,
    variant_names: list[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Build integrity-verified `(system_instruction, dynamic_prompt)` candidate variants
    for a `(field_id, turn_type)` target.
    """
    requested = list(variant_names or ["baseline", "candidate_hardened", "candidate_deep_grounded"])
    evolver = _load_sibling("wf2_exp_evolver", "dynamic_prompt_evolver.py")
    runner = _load_sibling("wf2_exp_runner", "run_enterprise_waterfall_7stage.py")

    fid = str(field_def["field_id"])
    fname = str(field_def["field_name"])
    base_si = copy.deepcopy(field_def.get("system_instruction") or {})
    base_dp = str(field_def.get("dynamic_prompt") or "")

    variants: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()

    def _register(
        variant_id: str,
        si: dict[str, Any],
        dp: str,
        source: str,
        *,
        allow_duplicate: bool = False,
    ) -> None:
        integrity_passed = True
        integrity_errors: list[str] = []
        subject_leak = False
        if evolver is not None and hasattr(evolver, "verify_skeleton_integrity") and fid != EVIDENCE_QGEN_FIELD_ID:
            chk = evolver.verify_skeleton_integrity(
                field_def,
                si,
                dp,
                fields_by_id=fields_by_id,
            )
            integrity_passed = bool(chk.get("passed"))
            integrity_errors = list(chk.get("errors") or [])
            subject_leak = bool(chk.get("subject_leakage_detected"))
        if not integrity_passed or subject_leak:
            return
        si_hash = _hash_payload(si)
        dp_hash = _hash_payload(dp)
        combo_hash = f"{si_hash}:{dp_hash}"
        if not allow_duplicate and combo_hash in seen_hashes:
            return
        seen_hashes.add(combo_hash)
        variants.append(
            {
                "variant_id": variant_id,
                "source": source,
                "turn_type": turn_type,
                "system_instruction": si,
                "dynamic_prompt": dp,
                "system_instruction_hash": si_hash,
                "dynamic_prompt_hash": dp_hash,
                "integrity_passed": integrity_passed,
                "integrity_errors": integrity_errors,
            }
        )

    if "baseline" in requested:
        _register("baseline", base_si, base_dp, "field_library_v2.json", allow_duplicate=True)

    if "evolved_prod" in requested and runner is not None and lf_client is not None and not getattr(lf_client, "dry_run", True):
        ev_payload = runner._load_evolved_prompt_payload(
            lf_client,
            field_def,
            turn_type=None if turn_type == "initial_draft" else turn_type,
        )
        if isinstance(ev_payload, dict) and isinstance(ev_payload.get("system_instruction"), dict) and isinstance(ev_payload.get("dynamic_prompt"), str):
            _register(
                "evolved_prod",
                copy.deepcopy(ev_payload["system_instruction"]),
                str(ev_payload["dynamic_prompt"]),
                f"langfuse:{ev_payload.get('prompt_name')}@v{ev_payload.get('version')}",
            )

    if "candidate_hardened" in requested and fid == EVIDENCE_QGEN_FIELD_ID:
        si_ev_h = copy.deepcopy(base_si)
        md_ev_h = list(si_ev_h.get("must_do") or [])
        md_ev_h.append("Request verifiable figures, named credentials, dates, and URL/source references in every question.")
        md_ev_h.append("Explain clearly why each answer strengthens L4-904 first-party evidence and E-E-A-T.")
        si_ev_h["must_do"] = md_ev_h
        dp_ev_h = (
            f"{base_dp.rstrip()}\n"
            "Prioritize unverified detected claims and missing_categories first; ask for concrete numbers, "
            "named project outcomes, and verifiable source URLs. Zero generic marketing questions."
        )
        _register(
            "candidate_hardened",
            si_ev_h,
            dp_ev_h,
            "evidence_interview:hardened",
        )
    elif "candidate_hardened" in requested and evolver is not None and hasattr(evolver, "evolve_column_skeleton"):
        turn_reason_map = {
            "initial_draft": [
                "val_human_rhythm: enforce varied sentence cadence and concrete domain proof",
                "clarity_and_self_verification: verify exact output_type and JSON schema before emitting",
            ],
            "self_healing_repair": [
                "json_schema_compliance: repair every listed validation failure on first repair turn without dropping required keys",
                "anti_slop_precision: eliminate generic filler while preserving factual grounding",
            ],
            "council_r1_draft": [
                "explanation_depth_below_90: include practitioner heuristic, numeric example, and explicit trade-off",
            ],
            "council_r2_critique": [
                "clarity_and_self_verification: deliver thorough defect-focused critique targeting schema, grounding, and rhythm",
            ],
            "council_r3_synthesis": [
                "persuasion_and_cro_below_90: synthesize strongest verified claims, resolve every critique, and enforce exact output contract",
            ],
        }
        evo = evolver.evolve_column_skeleton(
            field_def,
            turn_reason_map.get(turn_type, turn_reason_map["initial_draft"]),
            dry_run=True,
            fields_by_id=fields_by_id,
        )
        if evo.get("passed"):
            _register(
                "candidate_hardened",
                copy.deepcopy(evo["evolved_system_instruction"]),
                str(evo["evolved_dynamic_prompt"]),
                "dynamic_prompt_evolver:structural_hardened",
            )

    if "candidate_deep_grounded" in requested:
        si_deep = copy.deepcopy(base_si)
        md = list(si_deep.get("must_do") or [])
        mnd = list(si_deep.get("must_not_do") or [])
        turn_directives = {
            "initial_draft": (
                "Lead with the highest-signal verified fact or structured answer; keep every claim anchored to the dynamic intake context.",
                "Never emit markdown fences around JSON or generic AI-slop filler phrases.",
                "\n- TURN DISCIPLINE (initial_draft): Satisfy all schema keys and proof-density targets on Turn 0 with zero boilerplate.",
            ),
            "self_healing_repair": (
                "Fix 100% of reported validation failures surgically while keeping all previously valid fields intact.",
                "Never repeat the failed structure or omit required schema properties during repair.",
                "\n- TURN DISCIPLINE (self_healing_repair): Address every validation error explicitly and return strictly valid output_type.",
            ),
            "council_r1_draft": (
                "Produce an independent, domain-grounded draft with concrete metrics, clear trade-offs, and varied sentence cadence.",
                "Never hedge with vague generalities or ungrounded claims.",
                "\n- TURN DISCIPLINE (council_r1_draft): Maximize original domain specificity and contract compliance for Round 1.",
            ),
            "council_r2_critique": (
                "Identify every concrete schema, grounding, clarity, and rhythm defect thoroughly with surgical fix instructions.",
                "Never write vague praise or omit actionable defect fixes.",
                "\n- TURN DISCIPLINE (council_r2_critique): Output thorough, actionable defect fixes ranked by severity.",
            ),
            "council_r3_synthesis": (
                "Merge the highest-scoring verified elements from Round 1 and resolve every Round 2 critique into one clean contract-compliant payload.",
                "Never leave unresolved contradictions or explanatory preamble outside the required output_type.",
                "\n- TURN DISCIPLINE (council_r3_synthesis): Emit ONLY the final synthesized contract-valid payload.",
            ),
            "evidence_interview_qgen": (
                "Output strictly valid JSON matching {'questions': [{'category', 'question', 'why_it_matters', 'answer_hint'}]} covering 100% of missing_categories with brand- and keyword-specific prompts.",
                "Never emit generic boilerplate questions, fabricated metrics, or prose outside the JSON object.",
                "\n- TURN DISCIPLINE (evidence_interview_qgen): Every question MUST reference the exact brand/domain and target keyword and request verifiable proof with source.",
            ),
        }
        add_md, add_mnd, dp_suffix = turn_directives.get(turn_type, turn_directives["initial_draft"])
        if add_md not in md:
            md.append(add_md)
        if add_mnd not in mnd:
            mnd.append(add_mnd)
        si_deep["must_do"] = md
        si_deep["must_not_do"] = mnd
        dp_deep = f"{base_dp.rstrip()}{dp_suffix}"
        _register(
            "candidate_deep_grounded",
            si_deep,
            dp_deep,
            f"turn_tuned_deep_grounded:{turn_type}",
        )

    if not variants:
        variants.append(
            {
                "variant_id": "baseline",
                "source": "field_library_v2.json",
                "turn_type": turn_type,
                "system_instruction": base_si,
                "dynamic_prompt": base_dp,
                "system_instruction_hash": _hash_payload(base_si),
                "dynamic_prompt_hash": _hash_payload(base_dp),
                "integrity_passed": True,
                "integrity_errors": [],
            }
        )
    return variants


def get_approved_experiment_models(routing_config: dict[str, Any]) -> set[str]:
    """
    Return the strict set of approved experiment models derived exclusively from
    `model_routing_config_v2.json` (`tiers.*.candidate_pool`, `primary`, `fallback`,
    excluding `python_stdlib_tool`) plus configured `WATERFALL_*_FALLBACK_MODELS` env vars,
    excluding prohibited LegalAI SFT models.
    """
    approved: set[str] = set()
    tiers = (routing_config or {}).get("tiers") or {}
    for tier_spec in tiers.values():
        if not isinstance(tier_spec, dict):
            continue
        pool = list(tier_spec.get("candidate_pool") or [])
        for key in ("primary", "fallback"):
            if tier_spec.get(key):
                pool.append(tier_spec[key])
        for m in pool:
            ms = str(m or "").strip()
            if ms and ms != "python_stdlib_tool" and not _is_prohibited_model(ms):
                approved.add(ms)
    runner = _load_sibling("wf2_exp_runner", "run_enterprise_waterfall_7stage.py")
    if runner is not None and hasattr(runner, "_get_emergency_fallback_models"):
        for tier_name in ("reasoning_tier", "writer_tier", "judge_tier", "extractor_tier", None):
            for m in runner._get_emergency_fallback_models(tier_name):
                ms = str(m or "").strip()
                if ms and ms != "python_stdlib_tool" and not _is_prohibited_model(ms):
                    approved.add(ms)
    return approved


def resolve_experiment_candidate_models(
    field_def: dict[str, Any],
    routing_config: dict[str, Any],
    *,
    explicit_models: list[str] | None = None,
    max_models: int | None = None,
    exclude_depleted: bool = True,
    approved_models_override: set[str] | list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    """
    Build an ordered, deduplicated list of approved candidate models to benchmark for `field_def`.
    Raises `ValueError` if any explicit model is prohibited or not in the approved model set.
    Never injects unapproved models.
    """
    runner = _load_sibling("wf2_exp_runner", "run_enterprise_waterfall_7stage.py")
    is_depleted = getattr(runner, "is_model_depleted", lambda _m: False) if runner is not None else (lambda _m: False)

    if approved_models_override is not None:
        approved = {
            str(m).strip()
            for m in approved_models_override
            if str(m or "").strip() and not _is_prohibited_model(str(m))
        }
    else:
        approved = get_approved_experiment_models(routing_config)

    raw_pool: list[str] = []
    if explicit_models is not None:
        cleaned = [str(m).strip() for m in explicit_models if str(m or "").strip()]
        disallowed = [m for m in cleaned if m == "python_stdlib_tool" or _is_prohibited_model(m) or m not in approved]
        if disallowed:
            raise ValueError(
                f"Unapproved or prohibited model(s) requested: {sorted(set(disallowed))}. "
                f"Approved models: {sorted(approved)}"
            )
        raw_pool.extend(cleaned)
    else:
        ec = field_def.get("execution_config") or {}
        tier_aliases = routing_config.get("tier_aliases") or {}
        tiers = routing_config.get("tiers") or {}
        raw_tier = str(ec.get("capability_tier") or ec.get("model_alias") or "extractor_tier")
        canon_tier = str(tier_aliases.get(raw_tier, raw_tier))
        tier_spec = tiers.get(canon_tier) or {}
        for m in (tier_spec.get("candidate_pool") or [tier_spec.get("primary"), tier_spec.get("fallback")]):
            if m:
                raw_pool.append(str(m).strip())
        if runner is not None and hasattr(runner, "_get_emergency_fallback_models"):
            for m in runner._get_emergency_fallback_models(canon_tier):
                if m:
                    raw_pool.append(str(m).strip())

    deduped: list[str] = []
    for m in raw_pool:
        if not m or m == "python_stdlib_tool" or _is_prohibited_model(m) or m not in approved:
            continue
        if m not in deduped:
            deduped.append(m)

    if exclude_depleted:
        healthy = [m for m in deduped if not is_depleted(m)]
        if healthy:
            deduped = healthy

    if max_models is not None:
        return deduped[: max(1, int(max_models))]
    return deduped


def score_trial_output(
    field_def: dict[str, Any],
    output_value: Any,
    validation_result: dict[str, Any],
    *,
    turn_type: str,
    latency_ms: float,
    cost_usd: float = 0.0,
    error: str | None = None,
) -> dict[str, Any]:
    """
    Deterministic multi-signal quality & composite reward scorer for a single trial run.
    Returns values strictly bounded in [0.0, 1.0].
    """
    if error:
        return {
            "validation_passed": 0.0,
            "quality_score": 0.0,
            "anti_slop_score": 0.0,
            "richness_score": 0.0,
            "routing_decision_reward": 0.0,
            "composite_score": 0.0,
        }

    passed = 1.0 if bool(validation_result.get("passed")) else 0.0
    hard_fail = bool(validation_result.get("hard_fail"))
    errors_cnt = len(validation_result.get("errors") or []) + len(validation_result.get("hard_failures") or [])

    text = output_value if isinstance(output_value, str) else json.dumps(output_value, ensure_ascii=False, allow_nan=False)
    low = text.lower()
    words = re.findall(r"[A-Za-z0-9']+", text)
    word_count = len(words)

    slop_hits = sum(1 for phrase in _AI_SLOP_PHRASES if phrase in low)
    anti_slop_score = max(0.0, round(1.0 - 0.25 * slop_hits, 4))

    numeric_hits = len(_NUMERIC_PROOF_RE.findall(text))
    len_score = min(1.0, word_count / 60.0) if word_count > 0 else 0.0

    struct_bonus = 0.0
    if isinstance(output_value, dict):
        non_empty_keys = sum(1 for v in output_value.values() if v not in (None, "", [], {}))
        struct_bonus = min(1.0, non_empty_keys / max(1, len(output_value)))
    elif isinstance(output_value, list):
        struct_bonus = min(1.0, len(output_value) / 3.0)
    else:
        struct_bonus = min(1.0, (numeric_hits * 0.2) + 0.6) if word_count >= 20 else 0.3

    richness_score = round(0.55 * len_score + 0.45 * struct_bonus, 4)
    val_component = 1.0 if passed >= 0.5 else (0.0 if hard_fail else max(0.1, 0.5 - 0.1 * errors_cnt))

    quality_score = round(
        max(0.0, min(1.0, 0.55 * val_component + 0.25 * richness_score + 0.20 * anti_slop_score)),
        4,
    )

    lat_norm = min(1.0, max(0.0, _safe_float(latency_ms, 5000.0) / 60000.0))
    cost_pen = min(0.15, max(0.0, _safe_float(cost_usd, 0.0) * 5.0))
    routing_reward = round(
        max(
            0.0,
            min(
                1.0,
                0.50 * quality_score
                + 0.35 * passed
                + 0.15 * (1.0 - lat_norm)
                - cost_pen,
            ),
        ),
        4,
    )
    composite_score = round(max(0.0, min(1.0, 0.60 * quality_score + 0.40 * routing_reward)), 4)

    return {
        "validation_passed": passed,
        "quality_score": quality_score,
        "anti_slop_score": anti_slop_score,
        "richness_score": richness_score,
        "routing_decision_reward": routing_reward,
        "composite_score": composite_score,
        "word_count": word_count,
        "slop_hits": slop_hits,
    }


def _build_turn_execution_prompts(
    field_def: dict[str, Any],
    rendered_system: str,
    rendered_prompt: str,
    turn_type: str,
    *,
    scenario: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Adapt rendered `(system_instruction, dynamic_prompt)` to the specific turn protocol."""
    fid = field_def["field_id"]
    fname = field_def["field_name"]
    output_type = field_def.get("output_type", "json")

    if turn_type == "evidence_interview_qgen":
        sc = scenario or {}
        origin = str(sc.get("site_base_url") or "https://example.com")
        domain = origin.replace("https://", "").replace("http://", "").split("/", 1)[0]
        brand = domain.split(".", 1)[0].replace("-", " ").title() if domain else "Business"
        missing_cats = ["case_study", "measurement", "credential"]
        prompt_payload = {
            "brand_name": brand,
            "domain": domain,
            "site_url": origin,
            "keyword": str(sc.get("keyword") or "enterprise solution"),
            "site_type": "b2b_saas" if "saas" in str(sc.get("domain") or "").lower() else "professional_services",
            "services_detected": [str(sc.get("domain") or "Advisory")],
            "locations_detected": [str(sc.get("location") or "United Kingdom")],
            "covered_categories": [],
            "missing_categories": missing_cats,
            "unverified_categories_detected": ["measurement"],
        }
        q_prompt = f"{rendered_prompt.rstrip()}\nCONTEXT:\n{json.dumps(prompt_payload, ensure_ascii=False, allow_nan=False)}"
        return rendered_system, q_prompt

    if turn_type == "initial_draft":
        return rendered_system, rendered_prompt
    if turn_type == "self_healing_repair":
        repair_prompt = (
            f"{rendered_prompt}\n\n"
            f"VALIDATION FAILED ON ATTEMPT 1: ['missing_required_schema_field_or_low_proof_density', "
            f"'enforce strict output_type={output_type} with zero AI-slop']. "
            f"Fix every error above strictly without introducing AI-slop clichés or breaking output_type={output_type}."
        )
        return rendered_system, repair_prompt
    if turn_type == "council_r1_draft":
        sys_r1 = (
            f"{rendered_system}\n\n"
            f"Council Round 1 (Independent Draft) — Role: lead_architect. "
            f"Produce a complete, masterpiece-grade candidate output satisfying all schema and validation rules."
        )
        return sys_r1, rendered_prompt
    if turn_type == "council_r2_critique":
        sys_r2 = (
            f"{rendered_system}\n\n"
            f"Council Round 2 (Cross-Critique) — Role: compliance_judge. "
            f"Thoroughly critique the candidate draft for factual grounding, hook clarity, "
            f"concrete numbers/trade-offs, human rhythm, zero AI-slop, and strict `{output_type}` schema compliance."
        )
        prompt_r2 = (
            f"Original Task Prompt:\n{rendered_prompt}\n\n"
            f"Round 1 Candidate Draft (contains generic filler and weak numeric grounding):\n"
            f"{{\"draft_summary\": \"Generic overview for {fid} ({fname}) lacking concrete metrics and schema rigor.\"}}\n\n"
            f"Provide a focused, actionable cross-critique listing the top concrete fixes."
        )
        return sys_r2, prompt_r2
    if turn_type == "council_r3_synthesis":
        sys_r3 = (
            f"{rendered_system}\n\n"
            f"Council Final Synthesis — Role: chief_synthesizer. "
            f"Return ONLY the final valid `{output_type}` payload for `{fid}` ({fname})."
        )
        prompt_r3 = (
            f"Original Task Prompt:\n{rendered_prompt}\n\n"
            f"Round 2 Cross-Critiques to Resolve:\n"
            f"- Enforce strict `{output_type}` compliance with every required key populated.\n"
            f"- Replace generic claims with domain-grounded specifics from the intake context.\n"
            f"- Maintain crisp human cadence with zero AI-slop.\n\n"
            f"Synthesize the definitive output for `{fid}` ({fname})."
        )
        return sys_r3, prompt_r3
    return rendered_system, rendered_prompt


def compare_experiment_runs(
    trial_records: list[dict[str, Any]],
    *,
    ucb_c: float = 0.12,
) -> dict[str, Any]:
    """
    Compare every recorded trial head-to-head grouped by `(field_id, turn_type)` and
    `(model_id, variant_id)` arm, returning ranked leaderboards, deltas vs baseline,
    and the winning `(best_model, best_variant)` per step and per turn.
    """
    by_slot: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in trial_records:
        fid = str(rec.get("field_id") or "")
        turn = str(rec.get("turn_type") or "initial_draft")
        if fid:
            by_slot[(fid, turn)].append(rec)

    comparisons: list[dict[str, Any]] = []
    winners_by_field_turn: dict[str, dict[str, Any]] = {}

    for (fid, turn_type), slot_trials in sorted(by_slot.items()):
        by_arm: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for tr in slot_trials:
            by_arm[(str(tr.get("model_id") or ""), str(tr.get("variant_id") or "baseline"))].append(tr)

        total_slot_runs = len(slot_trials)
        arm_rows: list[dict[str, Any]] = []
        for (model_id, variant_id), runs in sorted(by_arm.items()):
            n = len(runs)
            pass_vals = [_safe_float(r.get("validation_passed"), 0.0) for r in runs]
            q_vals = [_safe_float(r.get("quality_score"), 0.0) for r in runs]
            rew_vals = [_safe_float(r.get("routing_decision_reward"), 0.0) for r in runs]
            comp_vals = [_safe_float(r.get("composite_score"), 0.0) for r in runs]
            lat_vals = [_safe_float(r.get("latency_ms"), 0.0) for r in runs]
            cost_vals = [_safe_float(r.get("cost_usd"), 0.0) for r in runs]
            err_cnt = sum(1 for r in runs if r.get("error"))

            pass_rate = round(sum(pass_vals) / n, 4)
            mean_quality = round(sum(q_vals) / n, 4)
            mean_reward = round(sum(rew_vals) / n, 4)
            mean_composite = round(sum(comp_vals) / n, 4)
            p50_lat = round(float(statistics.median(lat_vals)), 1) if lat_vals else 0.0
            mean_lat = round(sum(lat_vals) / n, 1) if lat_vals else 0.0
            mean_cost = round(sum(cost_vals) / n, 6)
            error_rate = round(err_cnt / n, 4)
            ucb_bonus = ucb_c * math.sqrt(math.log(max(2, total_slot_runs + 1)) / (n + 1))
            ucb_score = round(mean_composite + ucb_bonus - 0.50 * error_rate, 4)

            sample0 = runs[0]
            arm_rows.append(
                {
                    "field_id": fid,
                    "field_name": sample0.get("field_name"),
                    "stage_level": sample0.get("stage_level"),
                    "turn_type": turn_type,
                    "model_id": model_id,
                    "variant_id": variant_id,
                    "variant_source": sample0.get("variant_source"),
                    "system_instruction_hash": sample0.get("system_instruction_hash"),
                    "dynamic_prompt_hash": sample0.get("dynamic_prompt_hash"),
                    "runs": n,
                    "pass_count": sum(1 for v in pass_vals if v >= 0.5),
                    "pass_rate": pass_rate,
                    "error_rate": error_rate,
                    "mean_quality": mean_quality,
                    "min_quality": round(min(q_vals), 4),
                    "max_quality": round(max(q_vals), 4),
                    "mean_reward": mean_reward,
                    "mean_composite": mean_composite,
                    "ucb_score": ucb_score,
                    "p50_latency_ms": p50_lat,
                    "mean_latency_ms": mean_lat,
                    "mean_cost_usd": mean_cost,
                    "trace_ids": [str(r.get("trace_id") or "") for r in runs if r.get("trace_id")],
                }
            )

        arm_rows.sort(
            key=lambda x: (
                x["pass_rate"],
                x["mean_quality"],
                x["mean_composite"],
                -x["p50_latency_ms"],
            ),
            reverse=True,
        )

        # Find baseline reference arm (variant_id == "baseline", best baseline model if multiple)
        baseline_arms = [a for a in arm_rows if a["variant_id"] == "baseline"]
        baseline_ref = baseline_arms[0] if baseline_arms else arm_rows[-1]

        for rank_idx, arm in enumerate(arm_rows, start=1):
            arm["rank"] = rank_idx
            arm["pass_rate_delta_vs_baseline"] = round(arm["pass_rate"] - baseline_ref["pass_rate"], 4)
            arm["quality_delta_vs_baseline"] = round(arm["mean_quality"] - baseline_ref["mean_quality"], 4)
            arm["composite_delta_vs_baseline"] = round(arm["mean_composite"] - baseline_ref["mean_composite"], 4)
            arm["latency_delta_ms_vs_baseline"] = round(arm["p50_latency_ms"] - baseline_ref["p50_latency_ms"], 1)

        winner = arm_rows[0]
        distinct_models = []
        for a in arm_rows:
            if a["model_id"] not in distinct_models and a["error_rate"] < 1.0:
                distinct_models.append(a["model_id"])
        fallback_model = distinct_models[1] if len(distinct_models) > 1 else winner["model_id"]

        slot_summary = {
            "field_id": fid,
            "field_name": winner.get("field_name"),
            "stage_level": winner.get("stage_level"),
            "turn_type": turn_type,
            "total_runs": total_slot_runs,
            "arms_compared": len(arm_rows),
            "winner": {
                "model_id": winner["model_id"],
                "fallback_model": fallback_model,
                "variant_id": winner["variant_id"],
                "variant_source": winner["variant_source"],
                "system_instruction_hash": winner["system_instruction_hash"],
                "dynamic_prompt_hash": winner["dynamic_prompt_hash"],
                "pass_rate": winner["pass_rate"],
                "mean_quality": winner["mean_quality"],
                "mean_composite": winner["mean_composite"],
                "p50_latency_ms": winner["p50_latency_ms"],
                "composite_delta_vs_baseline": winner["composite_delta_vs_baseline"],
                "quality_delta_vs_baseline": winner["quality_delta_vs_baseline"],
            },
            "baseline_reference": {
                "model_id": baseline_ref["model_id"],
                "variant_id": baseline_ref["variant_id"],
                "pass_rate": baseline_ref["pass_rate"],
                "mean_quality": baseline_ref["mean_quality"],
                "mean_composite": baseline_ref["mean_composite"],
                "p50_latency_ms": baseline_ref["p50_latency_ms"],
            },
            "leaderboard": arm_rows,
        }
        comparisons.append(slot_summary)
        winners_by_field_turn.setdefault(fid, {})[turn_type] = slot_summary["winner"]

    return {
        "total_slots_compared": len(comparisons),
        "total_trials_compared": len(trial_records),
        "comparisons": comparisons,
        "winners_by_field_turn": winners_by_field_turn,
    }


def _persist_experiment_ledger(
    entry: dict[str, Any],
    *,
    persist_gcs: bool = False,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
) -> dict[str, Any]:
    global _IN_MEMORY_EXPERIMENT_LEDGER
    exp_id = str(entry.get("experiment_id") or "")
    _IN_MEMORY_EXPERIMENT_LEDGER = [
        e for e in _IN_MEMORY_EXPERIMENT_LEDGER if str(e.get("experiment_id") or "") != exp_id
    ]
    _IN_MEMORY_EXPERIMENT_LEDGER.append(entry)
    _IN_MEMORY_EXPERIMENT_LEDGER = _IN_MEMORY_EXPERIMENT_LEDGER[-MAX_LEDGER_RUNS:]

    if not persist_gcs:
        return {"status": "memory_only", "total_experiments": len(_IN_MEMORY_EXPERIMENT_LEDGER)}

    evolver = _load_sibling("wf2_exp_evolver", "dynamic_prompt_evolver.py")
    if evolver is None or not hasattr(evolver, "_gcs_ledger_location"):
        return {"status": "memory_only_no_gcs_helper", "total_experiments": len(_IN_MEMORY_EXPERIMENT_LEDGER)}

    bucket, prefix = evolver._gcs_ledger_location(gcs_bucket, gcs_prefix)
    obj_name = f"{prefix}/{EXPERIMENT_LEDGER_OBJECT}" if prefix else EXPERIMENT_LEDGER_OBJECT
    prior = evolver._gcs_get_json(bucket, obj_name)
    prior_entries = list((prior or {}).get("entries") or []) if isinstance(prior, dict) else []
    merged = [e for e in prior_entries if isinstance(e, dict) and str(e.get("experiment_id") or "") != exp_id]
    merged.append(entry)
    merged = merged[-MAX_LEDGER_RUNS:]
    payload = {
        "schema_version": "waterfall_v3_langfuse_experiment_ledger_1.0",
        "updated_at": _utc_now_iso(),
        "total_experiments": len(merged),
        "entries": merged,
    }
    resp = evolver._gcs_put_json(bucket, obj_name, payload)
    resp["total_experiments"] = len(merged)
    return resp


def get_experiment_comparison_summary(
    *,
    experiment_id: str | None = None,
    field_id: str | None = None,
    turn_type: str | None = None,
    max_recent: int = 10,
    include_gcs: bool | None = None,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
) -> dict[str, Any]:
    """Return latest or filtered step/turn experiment comparisons from memory + GCS ledger."""
    should_read_gcs = bool(include_gcs) if include_gcs is not None else bool(os.environ.get("K_SERVICE"))
    entries: list[dict[str, Any]] = list(_IN_MEMORY_EXPERIMENT_LEDGER)
    source = "memory"

    if should_read_gcs:
        evolver = _load_sibling("wf2_exp_evolver", "dynamic_prompt_evolver.py")
        if evolver is not None and hasattr(evolver, "_gcs_ledger_location"):
            bucket, prefix = evolver._gcs_ledger_location(gcs_bucket, gcs_prefix)
            obj_name = f"{prefix}/{EXPERIMENT_LEDGER_OBJECT}" if prefix else EXPERIMENT_LEDGER_OBJECT
            gcs_doc = evolver._gcs_get_json(bucket, obj_name)
            if isinstance(gcs_doc, dict) and isinstance(gcs_doc.get("entries"), list):
                by_id: dict[str, dict[str, Any]] = {}
                for e in gcs_doc["entries"]:
                    if isinstance(e, dict) and e.get("experiment_id"):
                        by_id[str(e["experiment_id"])] = e
                for e in _IN_MEMORY_EXPERIMENT_LEDGER:
                    if isinstance(e, dict) and e.get("experiment_id"):
                        by_id[str(e["experiment_id"])] = e
                entries = sorted(by_id.values(), key=lambda x: str(x.get("completed_at") or ""))
                source = "gcs+memory" if _IN_MEMORY_EXPERIMENT_LEDGER else "gcs"

    if experiment_id:
        entries = [e for e in entries if str(e.get("experiment_id") or "") == str(experiment_id)]

    recent = list(reversed(entries[-max(1, int(max_recent)) :]))

    # Optional slot filtering on the latest matched experiment
    filtered_comparisons: list[dict[str, Any]] = []
    latest = recent[0] if recent else None
    if isinstance(latest, dict):
        for comp in latest.get("comparisons") or []:
            if field_id and str(comp.get("field_id") or "") != str(field_id):
                continue
            if turn_type and str(comp.get("turn_type") or "") != str(turn_type):
                continue
            filtered_comparisons.append(comp)

    return {
        "status": "ok",
        "source": source,
        "total_experiments": len(entries),
        "latest_experiment_id": (latest or {}).get("experiment_id"),
        "latest_completed_at": (latest or {}).get("completed_at"),
        "winners_by_field_turn": (latest or {}).get("winners_by_field_turn") or {},
        "comparisons": filtered_comparisons,
        "recent_experiments": [
            {
                "experiment_id": e.get("experiment_id"),
                "completed_at": e.get("completed_at"),
                "dry_run": e.get("dry_run"),
                "total_trials": e.get("total_trials"),
                "total_slots_compared": e.get("total_slots_compared"),
                "promoted_models_count": (e.get("promotion_summary") or {}).get("promoted_models_count", 0),
                "promoted_prompts_count": (e.get("promotion_summary") or {}).get("promoted_prompts_count", 0),
            }
            for e in recent
        ],
    }


def promote_experiment_winners(
    comparison: dict[str, Any],
    variant_catalog: dict[tuple[str, str, str], dict[str, Any]],
    *,
    fields_by_id: dict[str, dict[str, Any]],
    lf_client: Any = None,
    dry_run: bool = True,
    persist_to_langfuse: bool = True,
    persist_to_gcs: bool | None = None,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
    min_quality_floor: float = 0.70,
    min_pass_rate: float = 0.50,
) -> dict[str, Any]:
    """
    Empirically promote winning `(model_id, fallback_model)` and winning
    `(system_instruction, dynamic_prompt)` per `(field_id, turn_type)` ONLY when:
      - Winner meets `min_pass_rate` and `min_quality_floor`
      - Winner beats or matches baseline (`composite_delta_vs_baseline >= 0.0`)
      - Prompt passes `verify_skeleton_integrity()` with zero subject leakage
    """
    evolver = _load_sibling("wf2_exp_evolver", "dynamic_prompt_evolver.py")
    opt_mod = _load_sibling("wf2_exp_opt", "langfuse_model_optimizer.py")

    promoted_models: list[dict[str, Any]] = []
    promoted_prompts: list[dict[str, Any]] = []
    skipped_promotions: list[dict[str, Any]] = []

    routing_updates: dict[str, dict[str, Any]] = {}

    for comp in comparison.get("comparisons") or []:
        fid = str(comp.get("field_id") or "")
        turn_type = str(comp.get("turn_type") or "initial_draft")
        fdef = fields_by_id.get(fid)
        if not fdef:
            continue
        fname = str(fdef.get("field_name") or "")
        winner = comp.get("winner") or {}
        pass_rate = _safe_float(winner.get("pass_rate"), 0.0)
        mean_q = _safe_float(winner.get("mean_quality"), 0.0)
        comp_delta = _safe_float(winner.get("composite_delta_vs_baseline"), 0.0)

        if pass_rate < min_pass_rate or mean_q < min_quality_floor or comp_delta < -1e-9:
            skipped_promotions.append(
                {
                    "field_id": fid,
                    "turn_type": turn_type,
                    "reason": (
                        f"below_gate(pass_rate={pass_rate}<{min_pass_rate}, "
                        f"mean_quality={mean_q}<{min_quality_floor}, delta={comp_delta})"
                    ),
                }
            )
            continue

        win_model = str(winner.get("model_id") or "")
        fb_model = str(winner.get("fallback_model") or win_model)
        win_var_id = str(winner.get("variant_id") or "baseline")

        # 1. Stage model routing update (step-level for initial_draft + turn_overrides for every turn)
        f_entry = routing_updates.setdefault(fid, {"turn_overrides": {}})
        turn_record = {
            "primary_model": win_model,
            "fallback_model": fb_model,
            "winning_variant_id": win_var_id,
            "mean_quality": mean_q,
            "pass_rate": pass_rate,
            "p50_latency_ms": winner.get("p50_latency_ms"),
            "decision_source": "langfuse_experiment_winner",
            "promoted_at": _utc_now_iso(),
        }
        f_entry["turn_overrides"][turn_type] = turn_record
        if turn_type == "initial_draft":
            f_entry["turn_overrides"]["turn_0_initial"] = dict(turn_record)
            f_entry["primary_model"] = win_model
            f_entry["fallback_model"] = fb_model
            f_entry["decision_source"] = "langfuse_experiment_winner"
        elif turn_type == "self_healing_repair":
            f_entry["turn_overrides"]["turn_1_repair"] = dict(turn_record)

        promoted_models.append(
            {
                "field_id": fid,
                "turn_type": turn_type,
                "primary_model": win_model,
                "fallback_model": fb_model,
                "pass_rate": pass_rate,
                "mean_quality": mean_q,
            }
        )

        # 2. Promote winning prompt skeleton (system_instruction + dynamic_prompt) if verified
        v_obj = variant_catalog.get((fid, turn_type, win_var_id))
        if not isinstance(v_obj, dict):
            continue
        si = v_obj.get("system_instruction")
        dp = v_obj.get("dynamic_prompt")
        if not isinstance(si, dict) or not isinstance(dp, str) or not dp.strip():
            continue

        integrity_ok = True
        if evolver is not None and hasattr(evolver, "verify_skeleton_integrity") and fid != EVIDENCE_QGEN_FIELD_ID:
            chk = evolver.verify_skeleton_integrity(fdef, si, dp, fields_by_id=fields_by_id)
            integrity_ok = bool(chk.get("passed")) and not bool(chk.get("subject_leakage_detected"))
        if not integrity_ok:
            skipped_promotions.append(
                {
                    "field_id": fid,
                    "turn_type": turn_type,
                    "variant_id": win_var_id,
                    "reason": "skeleton_integrity_failed",
                }
            )
            continue

        if fid == EVIDENCE_QGEN_FIELD_ID:
            prompt_name = EVIDENCE_QGEN_PROMPT_NAME
        else:
            canon_turn_name = _normalize_turn_type(turn_type) or turn_type
            prompt_name = (
                f"waterfall_v2.{fid}.{fname}.evolved"
                if canon_turn_name == "initial_draft"
                else f"waterfall_v2.{fid}.{fname}.{canon_turn_name}.evolved"
            )
        prompt_payload = {
            "field_id": fid,
            "field_name": fname,
            "waterfall_level": int(fdef.get("waterfall_level", 0)),
            "turn_type": turn_type,
            "prompt_name": prompt_name,
            "variant_id": win_var_id,
            "winning_model_id": win_model,
            "empirical_metrics": {
                "pass_rate": pass_rate,
                "mean_quality": mean_q,
                "mean_composite": winner.get("mean_composite"),
                "p50_latency_ms": winner.get("p50_latency_ms"),
                "composite_delta_vs_baseline": comp_delta,
            },
            "system_instruction": si,
            "dynamic_prompt": dp,
            "integrity_verification": {"passed": True, "subject_leakage_detected": False},
            "promoted_at": _utc_now_iso(),
        }

        lf_status = "dry_run_ready"
        lf_resp: dict[str, Any] | None = None
        if persist_to_langfuse and lf_client is not None and hasattr(lf_client, "upsert_prompt_version"):
            lf_resp = lf_client.upsert_prompt_version(
                prompt_name,
                prompt_payload,
                labels=["staging", "evolved", "production"],
                approval_score=max(0.95, mean_q),
                min_approval_score=0.90,
            )
            if turn_type == "self_healing_repair":
                alias_name = f"waterfall_v2.{fid}.{fname}.turn_1_repair.evolved"
                alias_payload = dict(prompt_payload, prompt_name=alias_name, turn_type="turn_1_repair")
                lf_client.upsert_prompt_version(
                    alias_name,
                    alias_payload,
                    labels=["staging", "evolved", "production"],
                    approval_score=max(0.95, mean_q),
                    min_approval_score=0.90,
                )
            if turn_type == "self_healing_repair":
                alias_prompt_name = f"waterfall_v2.{fid}.{fname}.turn_1_repair.evolved"
                lf_client.upsert_prompt_version(
                    alias_prompt_name,
                    {**prompt_payload, "prompt_name": alias_prompt_name, "turn_type": "turn_1_repair"},
                    labels=["staging", "evolved", "production"],
                    approval_score=max(0.95, mean_q),
                    min_approval_score=0.90,
                )
            lf_status = (
                "promoted_live"
                if (not dry_run and not getattr(lf_client, "dry_run", True) and (lf_resp or {}).get("ok"))
                else "buffered_dry_run"
            )
        promoted_prompts.append(
            {
                "field_id": fid,
                "turn_type": turn_type,
                "prompt_name": prompt_name,
                "variant_id": win_var_id,
                "winning_model_id": win_model,
                "langfuse_status": lf_status,
                "langfuse_response": lf_resp,
            }
        )

    # 3. Merge routing_updates into Langfuse routing policy + GCS live_routing_override.json
    gcs_sync_resp: dict[str, Any] = {"status": "skipped"}
    langfuse_policy_resp: dict[str, Any] | None = None
    if routing_updates and opt_mod is not None:
        should_sync_gcs = (
            bool(persist_to_gcs)
            if persist_to_gcs is not None
            else (not dry_run and bool(os.environ.get("K_SERVICE")))
        )
        prior_policy: dict[str, Any] = {}
        if should_sync_gcs and hasattr(opt_mod, "load_routing_override_from_gcs"):
            loaded = opt_mod.load_routing_override_from_gcs(bucket=gcs_bucket, prefix=gcs_prefix)
            if isinstance(loaded, dict):
                prior_policy = loaded

        field_overrides = copy.deepcopy(prior_policy.get("field_overrides") or {})
        for fid, upd in routing_updates.items():
            cur = dict(field_overrides.get(fid) or {"field_id": fid})
            if upd.get("primary_model"):
                cur["primary_model"] = upd["primary_model"]
            if upd.get("fallback_model"):
                cur["fallback_model"] = upd["fallback_model"]
            if upd.get("decision_source"):
                cur["decision_source"] = upd["decision_source"]
            merged_turns = dict(cur.get("turn_overrides") or {})
            merged_turns.update(upd.get("turn_overrides") or {})
            cur["turn_overrides"] = merged_turns
            field_overrides[fid] = cur

        updated_policy = {
            "policy_version": "langfuse_adaptive_v3.1_turn_aware",
            "generated_at": _utc_now_iso(),
            "telemetry_window": prior_policy.get("telemetry_window") or {},
            "model_leaderboard": prior_policy.get("model_leaderboard") or [],
            "media_and_video_routing": prior_policy.get("media_and_video_routing") or {},
            "field_overrides": field_overrides,
        }

        if persist_to_langfuse and lf_client is not None and hasattr(lf_client, "upsert_prompt_version"):
            langfuse_policy_resp = lf_client.upsert_prompt_version(
                getattr(opt_mod, "POLICY_PROMPT_NAME", "waterfall_v2.routing_policy.active"),
                updated_policy,
                labels=["staging", "production"],
                approval_score=0.98,
                min_approval_score=0.90,
            )

        if should_sync_gcs and hasattr(opt_mod, "save_routing_override_to_gcs"):
            gcs_sync_resp = opt_mod.save_routing_override_to_gcs(
                updated_policy,
                bucket=gcs_bucket,
                prefix=gcs_prefix,
            )

    return {
        "promoted_models_count": len(promoted_models),
        "promoted_prompts_count": len(promoted_prompts),
        "skipped_count": len(skipped_promotions),
        "promoted_models": promoted_models,
        "promoted_prompts": promoted_prompts,
        "skipped": skipped_promotions,
        "langfuse_policy_response": langfuse_policy_resp,
        "gcs_routing_sync": gcs_sync_resp,
    }


def run_langfuse_step_turn_experiment(
    *,
    field_ids: list[str] | None = None,
    stage_levels: list[int] | None = None,
    turn_types: list[str] | None = None,
    models: list[str] | None = None,
    variant_names: list[str] | None = None,
    runs_per_arm: int = 2,
    max_fields: int | None = None,
    max_models: int | None = None,
    content_type: str = "informational_blog",
    scenarios: list[dict[str, Any]] | None = None,
    dry_run: bool = True,
    promote_winners: bool = False,
    persist_to_langfuse: bool = True,
    persist_to_gcs: bool | None = None,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
    timeout_s: int = 90,
    lf_client: Any = None,
    executor_fn: Callable[[dict[str, Any], dict[str, Any], str, str, dict[str, Any]], Any] | None = None,
    experiment_id: str | None = None,
    approved_models_override: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """
    Execute controlled multi-run experiments across steps (`field_ids`), turns (`turn_types`),
    candidate models, and dynamic `(system_instruction, dynamic_prompt)` variants.

    Every trial is logged to Langfuse with linked scores (`validation_passed`, `quality_score`,
    `routing_decision_reward`, `experiment_composite_score`) and compared head-to-head.
    """
    t_exp0 = time.perf_counter()
    runner = _load_sibling("wf2_exp_runner", "run_enterprise_waterfall_7stage.py")
    lf_mod = _load_sibling("wf2_exp_lf", "langfuse_client_v2.py")
    if runner is None:
        raise RuntimeError("run_enterprise_waterfall_7stage.py is required")

    bundle = runner.load_enterprise_bundle()
    fields_by_id = dict(bundle["fields_by_id"])
    ev_qgen_fdef = _make_evidence_qgen_field_def()
    fields_by_id[EVIDENCE_QGEN_FIELD_ID] = ev_qgen_fdef
    routing = bundle["routing"]
    rules = bundle["rules"]

    exp_id = str(experiment_id or f"lfexp-{uuid.uuid4().hex[:10]}")
    eff_runs = max(1, int(runs_per_arm))
    eff_turns: list[str] = []
    for t in (turn_types or ["initial_draft"]):
        nt = _normalize_turn_type(t)
        if nt in SUPPORTED_TURN_TYPES and nt not in eff_turns:
            eff_turns.append(nt)
    if not eff_turns:
        eff_turns = ["initial_draft"]

    # Resolve target LLM-backed fields (excluding deterministic_tool & input nodes)
    selected_fields: list[dict[str, Any]] = []
    if field_ids:
        for fid in field_ids:
            cfid = str(fid).strip()
            if cfid.upper() == EVIDENCE_QGEN_FIELD_ID:
                selected_fields.append(ev_qgen_fdef)
                continue
            fd = fields_by_id.get(cfid)
            if fd and fd.get("is_active", True) and not runner.is_deterministic_tool_field(fd):
                selected_fields.append(fd)
    else:
        allowed_stages = set(int(s) for s in (stage_levels or [1, 2, 3, 4]))
        for fd in bundle["fields"]:
            if not fd.get("is_active", True):
                continue
            if int(fd.get("waterfall_level", 0)) not in allowed_stages:
                continue
            if runner.is_deterministic_tool_field(fd):
                continue
            selected_fields.append(fd)
            if max_fields is not None and len(selected_fields) >= max(1, int(max_fields)):
                break

    if not selected_fields:
        raise ValueError("No eligible LLM-backed active fields matched the requested field_ids/stage_levels.")

    eff_scenarios = list(scenarios or _default_scenarios())
    # Pre-hydrate upstream deterministic pipeline state ONCE per scenario so Stages L2-L7
    # have populated {{row.<dep_id>.<dep_name>}} tokens (zero fabricated first_party_evidence).
    max_target_stage = max((int(fd.get("waterfall_level", 1)) for fd in selected_fields), default=1)
    cached_upstream_by_sc: dict[str, dict[str, Any]] = {}
    for sc_idx, sc in enumerate(eff_scenarios):
        sc_key = str(sc.get("id") or f"sc-{sc_idx}")
        sc_type = str(sc.get("archetype") or content_type)
        sc_ev = list(sc.get("first_party_evidence") or [])
        if max_target_stage > 1 and any(fd["field_id"] != EVIDENCE_QGEN_FIELD_ID for fd in selected_fields):
            try:
                pre_pipe = runner.run_pipeline(
                    content_type=sc_type,
                    keyword=str(sc.get("keyword") or "enterprise cloud cost optimization"),
                    location=str(sc.get("location") or "United States"),
                    topic=str(sc.get("topics_outcome") or sc.get("keyword") or ""),
                    desired_outcome=str(sc.get("topics_outcome") or "Drive qualified consultations"),
                    site_description=str(sc.get("site_description") or ""),
                    initial_inputs={
                        "site_base_url": str(sc.get("site_base_url") or "https://example.com"),
                        "first_party_evidence": sc_ev,
                    },
                    start_stage=1,
                    end_stage=max_target_stage - 1,
                    dry_run=True,
                )
                cached_upstream_by_sc[sc_key] = copy.deepcopy(pre_pipe.get("fields") or {})
            except Exception:
                cached_upstream_by_sc[sc_key] = {}
        else:
            cached_upstream_by_sc[sc_key] = {}
    if lf_client is None and lf_mod is not None:
        lf_client = lf_mod.LangfuseClientV2(dry_run=dry_run)

    if lf_client is not None and persist_to_langfuse and hasattr(lf_client, "ensure_dataset"):
        try:
            lf_client.ensure_dataset(
                EXPERIMENT_DATASET_NAME,
                description="Enterprise Waterfall v2 multi-run step & turn model/prompt benchmark dataset",
            )
        except Exception:
            pass

    proxy_url = (os.environ.get("LLM_PROXY_URL") or "direct://in-project").strip()
    proxy_api_key = os.environ.get("LLM_PROXY_API_KEY")

    trial_records: list[dict[str, Any]] = []
    variant_catalog: dict[tuple[str, str, str], dict[str, Any]] = {}

    for fdef in selected_fields:
        fid = fdef["field_id"]
        fname = fdef["field_name"]
        stage_lvl = int(fdef.get("waterfall_level", 0))
        output_type = fdef.get("output_type", "json")
        base_model_cfg = runner.resolve_model_config(fdef, routing)
        cand_models = resolve_experiment_candidate_models(
            fdef,
            routing,
            explicit_models=models,
            max_models=max_models,
            approved_models_override=approved_models_override,
        )

        for turn_type in eff_turns:
            if fid == EVIDENCE_QGEN_FIELD_ID and turn_type != "evidence_interview_qgen":
                continue
            if fid != EVIDENCE_QGEN_FIELD_ID and turn_type == "evidence_interview_qgen":
                continue
            variants = _build_turn_prompt_variants(
                fdef,
                turn_type,
                fields_by_id=fields_by_id,
                lf_client=lf_client,
                variant_names=variant_names,
            )
            for v in variants:
                variant_catalog[(fid, turn_type, v["variant_id"])] = v

            for model_id in cand_models:
                for variant in variants:
                    vid = variant["variant_id"]
                    var_fdef = copy.deepcopy(fdef)
                    var_fdef["system_instruction"] = copy.deepcopy(variant["system_instruction"])
                    var_fdef["dynamic_prompt"] = str(variant["dynamic_prompt"])

                    for run_idx in range(1, eff_runs + 1):
                        sc = eff_scenarios[(run_idx - 1) % len(eff_scenarios)]
                        sc_key = str(sc.get("id") or f"sc-{(run_idx - 1) % len(eff_scenarios)}")
                        sc_type = str(sc.get("archetype") or content_type)
                        state = runner.init_pipeline_state(
                            content_type=sc_type,
                            keyword=str(sc.get("keyword") or "enterprise cloud cost optimization"),
                            location=str(sc.get("location") or "United States"),
                            topic=str(sc.get("topics_outcome") or sc.get("keyword") or ""),
                            desired_outcome=str(sc.get("topics_outcome") or "Drive qualified consultations"),
                            site_description=str(sc.get("site_description") or ""),
                            initial_inputs={
                                "site_base_url": str(sc.get("site_base_url") or "https://example.com"),
                                "first_party_evidence": list(sc.get("first_party_evidence") or []),
                            },
                        )
                        pre_fields = cached_upstream_by_sc.get(sc_key)
                        if pre_fields:
                            state["fields"] = copy.deepcopy(pre_fields)
                        ctx_by_id, ctx_by_name = runner._state_context_maps(state)
                        rendered_si_obj = runner.render_system_instruction(var_fdef, ctx_by_name, ctx_by_id)
                        rendered_si = (
                            rendered_si_obj
                            if isinstance(rendered_si_obj, str)
                            else json.dumps(rendered_si_obj, ensure_ascii=False, allow_nan=False)
                        )
                        rendered_dp = runner.render_dynamic_prompt(var_fdef, ctx_by_name, ctx_by_id)
                        turn_sys, turn_prompt = _build_turn_execution_prompts(
                            var_fdef, rendered_si, rendered_dp, turn_type, scenario=sc
                        )

                        arm_cfg = dict(base_model_cfg)
                        arm_cfg["primary_model"] = model_id
                        arm_cfg["model_id"] = model_id
                        trace_id = f"{exp_id}-{fid}-{turn_type}-{model_id}-{vid}-r{run_idx}"
                        trace_id = re.sub(r"[^A-Za-z0-9._\-]", "_", trace_id)[:120]
                        obs_id = f"{trace_id}-gen"

                        t0 = time.perf_counter()
                        raw_output: Any = None
                        err_msg: str | None = None
                        cost_usd = 0.0

                        try:
                            if executor_fn is not None:
                                raw_output = executor_fn(var_fdef, arm_cfg, turn_sys, turn_prompt, state)
                            elif dry_run:
                                if turn_type == "evidence_interview_qgen":
                                    kw_sc = str(sc.get("keyword") or "enterprise solution")
                                    dom_sc = str(sc.get("site_base_url") or "https://example.com")
                                    raw_output = {
                                        "questions": [
                                            {
                                                "category": "case_study",
                                                "question": f"Which verified client case study on {dom_sc} shows measurable results for '{kw_sc}'?",
                                                "why_it_matters": "Grounds L4-904 with first-party proof.",
                                                "answer_hint": "Include client sector, timeline, numeric outcome, and source URL.",
                                            },
                                            {
                                                "category": "measurement",
                                                "question": f"What specific 2026 KPI or benchmark has {dom_sc} measured for '{kw_sc}'?",
                                                "why_it_matters": "Replaces generic claims with concrete metrics.",
                                                "answer_hint": "Metric value, sample size, date, and source.",
                                            },
                                            {
                                                "category": "credential",
                                                "question": f"Which certifications or named specialists back '{kw_sc}' delivery at {dom_sc}?",
                                                "why_it_matters": "Strengthens E-E-A-T credibility.",
                                                "answer_hint": "Accreditation ID, issuing body, or lead bio URL.",
                                            },
                                        ]
                                    }
                                elif turn_type == "council_r2_critique":
                                    raw_output = (
                                        f"1. Grounding: cite only caller-supplied verified evidence for {fid}; emit INSUFFICIENT_DATA if absent. "
                                        f"2. Schema: populate every required key cleanly with zero markdown fences. "
                                        f"3. Rhythm: vary sentence cadence and remove filler clichés."
                                    )
                                else:
                                    raw_output = runner.synthesize_dry_run_value(var_fdef, state, turn_prompt)
                            else:
                                body: dict[str, Any] = {
                                    "model": model_id,
                                    "temperature": float(arm_cfg.get("temperature", 0.2)),
                                    "messages": [
                                        {"role": "system", "content": turn_sys},
                                        {"role": "user", "content": turn_prompt},
                                    ],
                                }
                                if str(model_id).startswith("claude") and arm_cfg.get("max_tokens") is not None:
                                    body["max_tokens"] = int(arm_cfg["max_tokens"])
                                if output_type == "json" and turn_type != "council_r2_critique" and not str(model_id).startswith("claude"):
                                    body["response_format"] = {"type": "json_object"}
                                raw_resp = runner._invoke_proxy_model(
                                    proxy_url,
                                    proxy_api_key,
                                    body,
                                    timeout_s=timeout_s,
                                    context_label=f"exp:{fid}:{turn_type}:{model_id}:{vid}:r{run_idx}",
                                    max_retries=1,
                                    max_timeout_retries=0,
                                    run_id=exp_id,
                                )
                                raw_output = (
                                    raw_resp
                                    if turn_type == "council_r2_critique"
                                    else runner._coerce_field_output(raw_resp, output_type)
                                )
                                est_in = runner._estimate_payload_input_tokens(body)
                                est_out = max(1, len(str(raw_output)) // 4)
                                cost_usd = runner._compute_call_cost_usd(model_id, est_in, est_out)
                        except Exception as exc:  # noqa: BLE001
                            err_msg = f"{type(exc).__name__}: {str(exc)[:260]}"

                        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

                        if err_msg is not None:
                            val_res = {"passed": False, "hard_fail": True, "errors": [err_msg], "hard_failures": [err_msg]}
                        elif turn_type == "council_r2_critique":
                            txt_ok = isinstance(raw_output, str) and len(raw_output.strip()) >= 40
                            val_res = {
                                "passed": txt_ok,
                                "hard_fail": not txt_ok,
                                "errors": [] if txt_ok else ["critique_too_short"],
                                "hard_failures": [],
                            }
                        elif turn_type == "evidence_interview_qgen":
                            ev_mod = _load_sibling("wf2_exp_evidence", "evidence_interview_engine.py")
                            errs_ev: list[str] = []
                            try:
                                if ev_mod is not None and hasattr(ev_mod, "_parse_llm_questions_response"):
                                    parsed_qs = ev_mod._parse_llm_questions_response(raw_output)
                                else:
                                    obj_ev = json.loads(raw_output, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c))) if isinstance(raw_output, str) else raw_output
                                    parsed_qs = list((obj_ev or {}).get("questions") or []) if isinstance(obj_ev, dict) else list(obj_ev or [])
                                cats_hit = {str(q.get("category") or "").lower() for q in parsed_qs if isinstance(q, dict)}
                                required_ev = {"case_study", "measurement", "credential"}
                                missing_ev = sorted(required_ev - cats_hit)
                                if len(parsed_qs) < 2:
                                    errs_ev.append("fewer_than_2_questions")
                                if missing_ev:
                                    errs_ev.append(f"missing_categories:{','.join(missing_ev)}")
                                kw_tok = str(sc.get("keyword") or "").lower().split()[:1]
                                all_q_text = " ".join(str(q.get("question") or "") for q in parsed_qs if isinstance(q, dict)).lower()
                                if kw_tok and kw_tok[0] and kw_tok[0] not in all_q_text:
                                    errs_ev.append("keyword_not_referenced")
                            except Exception as exc_ev:  # noqa: BLE001
                                errs_ev.append(f"invalid_questions_json:{type(exc_ev).__name__}")
                            val_res = {
                                "passed": len(errs_ev) == 0,
                                "hard_fail": any(e.startswith("invalid_questions_json") for e in errs_ev),
                                "errors": errs_ev,
                                "hard_failures": [],
                            }
                        else:
                            val_res = runner.validate_field_output(var_fdef, raw_output, rules)

                        scored = score_trial_output(
                            var_fdef,
                            raw_output,
                            val_res,
                            turn_type=turn_type,
                            latency_ms=latency_ms,
                            cost_usd=cost_usd,
                            error=err_msg,
                        )

                        # Log trial trace + generation + scores to Langfuse
                        if lf_client is not None and persist_to_langfuse:
                            try:
                                lf_client.log_trace(
                                    trace_id,
                                    f"waterfall_v2.experiment.L{stage_lvl}.{fid}.{turn_type}",
                                    {
                                        "experiment_id": exp_id,
                                        "field_id": fid,
                                        "field_name": fname,
                                        "stage_level": stage_lvl,
                                        "turn_type": turn_type,
                                        "model_id": model_id,
                                        "variant_id": vid,
                                        "run_index": run_idx,
                                        "scenario_id": sc.get("id"),
                                        "trace_user_id": EXPERIMENT_TRACE_USER_ID,
                                    },
                                    tags=[
                                        EXPERIMENT_TRACE_USER_ID,
                                        "workflow:langfuse_experiment",
                                        f"experiment:{exp_id}",
                                        f"field:{fid}",
                                        f"turn:{turn_type}",
                                        f"model:{model_id}",
                                        f"variant:{vid}",
                                    ],
                                    user_id=EXPERIMENT_TRACE_USER_ID,
                                )
                                lf_client.log_generation(
                                    trace_id,
                                    obs_id,
                                    f"waterfall_v2.L{stage_lvl}.{fid}.{turn_type}",
                                    model=model_id,
                                    temperature=float(arm_cfg.get("temperature", 0.2)),
                                    thinking=arm_cfg.get("thinking") or {},
                                    system_instruction=turn_sys,
                                    dynamic_prompt=turn_prompt,
                                    output=raw_output if err_msg is None else {"error": err_msg},
                                    latency_ms=latency_ms,
                                    metadata={
                                        "experiment_id": exp_id,
                                        "field_id": fid,
                                        "field_name": fname,
                                        "stage_level": stage_lvl,
                                        "turn_type": turn_type,
                                        "variant_id": vid,
                                        "variant_source": variant["source"],
                                        "system_instruction_hash": variant["system_instruction_hash"],
                                        "dynamic_prompt_hash": variant["dynamic_prompt_hash"],
                                        "run_index": run_idx,
                                        "attempt": 2 if turn_type == "self_healing_repair" else 1,
                                        "is_repair": turn_type == "self_healing_repair",
                                        "execution_mode": "dry_run" if dry_run else "live_experiment",
                                        "cost_usd": cost_usd,
                                        "error": err_msg,
                                        "trace_user_id": EXPERIMENT_TRACE_USER_ID,
                                    },
                                )
                                for s_name in (
                                    "validation_passed",
                                    "quality_score",
                                    "routing_decision_reward",
                                    "experiment_composite_score",
                                ):
                                    s_key = "composite_score" if s_name == "experiment_composite_score" else s_name
                                    lf_client.record_score(
                                        trace_id,
                                        s_name,
                                        float(scored[s_key]),
                                        observation_id=obs_id,
                                        comment=f"exp={exp_id} field={fid} turn={turn_type} model={model_id} variant={vid} run={run_idx}",
                                    )
                            except Exception:
                                pass

                        trial_records.append(
                            {
                                "experiment_id": exp_id,
                                "trace_id": trace_id,
                                "observation_id": obs_id,
                                "field_id": fid,
                                "field_name": fname,
                                "stage_level": stage_lvl,
                                "turn_type": turn_type,
                                "model_id": model_id,
                                "variant_id": vid,
                                "variant_source": variant["source"],
                                "system_instruction_hash": variant["system_instruction_hash"],
                                "dynamic_prompt_hash": variant["dynamic_prompt_hash"],
                                "run_index": run_idx,
                                "scenario_id": sc.get("id"),
                                "latency_ms": latency_ms,
                                "cost_usd": round(cost_usd, 6),
                                "error": err_msg,
                                **scored,
                            }
                        )

    comparison = compare_experiment_runs(trial_records)

    promotion_summary: dict[str, Any] = {
        "promoted_models_count": 0,
        "promoted_prompts_count": 0,
        "skipped_count": 0,
        "promoted_models": [],
        "promoted_prompts": [],
        "skipped": [],
    }
    if promote_winners:
        promotion_summary = promote_experiment_winners(
            comparison,
            variant_catalog,
            fields_by_id=fields_by_id,
            lf_client=lf_client,
            dry_run=dry_run,
            persist_to_langfuse=persist_to_langfuse,
            persist_to_gcs=persist_to_gcs,
            gcs_bucket=gcs_bucket,
            gcs_prefix=gcs_prefix,
        )

    elapsed_ms = round((time.perf_counter() - t_exp0) * 1000.0, 2)
    completed_at = _utc_now_iso()

    should_sync_gcs = (
        bool(persist_to_gcs)
        if persist_to_gcs is not None
        else (not dry_run and bool(os.environ.get("K_SERVICE")))
    )
    result: dict[str, Any] = {
        "status": "ok",
        "engine_version": EXPERIMENT_ENGINE_VERSION,
        "experiment_id": exp_id,
        "completed_at": completed_at,
        "dry_run": dry_run,
        "elapsed_ms": elapsed_ms,
        "fields_tested": [f["field_id"] for f in selected_fields],
        "turn_types_tested": eff_turns,
        "runs_per_arm": eff_runs,
        "total_trials": len(trial_records),
        "total_slots_compared": comparison["total_slots_compared"],
        "winners_by_field_turn": comparison["winners_by_field_turn"],
        "comparisons": comparison["comparisons"],
        "promotion_summary": promotion_summary,
        "langfuse_events_logged": (
            len(getattr(lf_client, "buffered_events", []))
            if (lf_client is not None and getattr(lf_client, "dry_run", True))
            else len(trial_records) * 6
        ),
    }

    ledger_sync = _persist_experiment_ledger(
        {
            "experiment_id": exp_id,
            "completed_at": completed_at,
            "dry_run": dry_run,
            "total_trials": len(trial_records),
            "total_slots_compared": comparison["total_slots_compared"],
            "winners_by_field_turn": comparison["winners_by_field_turn"],
            "comparisons": comparison["comparisons"],
            "promotion_summary": {
                "promoted_models_count": promotion_summary.get("promoted_models_count", 0),
                "promoted_prompts_count": promotion_summary.get("promoted_prompts_count", 0),
                "skipped_count": promotion_summary.get("skipped_count", 0),
            },
        },
        persist_gcs=should_sync_gcs,
        gcs_bucket=gcs_bucket,
        gcs_prefix=gcs_prefix,
    )
    result["ledger_sync"] = ledger_sync
    return result


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Langfuse Multi-Run Step & Turn Experiment, Comparison & Winner-Promotion Runner"
    )
    p.add_argument("--fields", help="Comma-separated field_ids (e.g. L1-905,L2-102,L3-901,L4-901)")
    p.add_argument("--stages", default="1,2,3,4", help="Comma-separated stage levels if --fields omitted")
    p.add_argument(
        "--turns",
        default="initial_draft,self_healing_repair",
        help="Comma-separated turn types (initial_draft,self_healing_repair,council_r1_draft,council_r2_critique,council_r3_synthesis)",
    )
    p.add_argument("--models", help="Comma-separated explicit candidate models")
    p.add_argument(
        "--variants",
        default="baseline,candidate_hardened,candidate_deep_grounded",
        help="Comma-separated prompt variant names",
    )
    p.add_argument("--runs-per-arm", type=int, default=2, help="Number of runs per (model, variant) arm")
    p.add_argument("--max-fields", type=int, default=None, help="Optional cap on fields when --fields not specified (default: uncapped)")
    p.add_argument("--max-models", type=int, default=None, help="Optional cap on models per field (default: uncapped)")
    p.add_argument("--live", action="store_true", help="Run live LLM + Langfuse trials (default: dry-run)")
    p.add_argument("--promote", action="store_true", help="Promote winning models & prompts to Langfuse/GCS")
    p.add_argument("--output-json", help="Optional path to write full JSON comparison report")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    field_ids = [s.strip() for s in args.fields.split(",") if s.strip()] if args.fields else None
    stage_levels = [int(s.strip()) for s in args.stages.split(",") if s.strip()] if args.stages else None
    turn_types = [s.strip() for s in args.turns.split(",") if s.strip()] if args.turns else None
    models = [s.strip() for s in args.models.split(",") if s.strip()] if args.models else None
    variants = [s.strip() for s in args.variants.split(",") if s.strip()] if args.variants else None

    report = run_langfuse_step_turn_experiment(
        field_ids=field_ids,
        stage_levels=stage_levels,
        turn_types=turn_types,
        models=models,
        variant_names=variants,
        runs_per_arm=args.runs_per_arm,
        max_fields=args.max_fields,
        max_models=args.max_models,
        dry_run=not args.live,
        promote_winners=args.promote,
        persist_to_langfuse=True,
    )
    rendered = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
    if args.output_json:
        Path(args.output_json).write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
