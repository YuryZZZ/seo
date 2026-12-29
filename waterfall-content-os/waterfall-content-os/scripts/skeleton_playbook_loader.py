#!/usr/bin/env python3
"""
Subject-Independent Dynamic Skeleton Playbook Loader (Enterprise Waterfall v3.0).

Loads `data/imports/enterprise_v2/skeleton_archetype_playbooks_v2.json` and
provides dynamic per-row and per-(row, column) enrichment overlays across all
4 content archetypes (`landing_page_sales`, `main_service_page`,
`informational_blog`, `technical_deep_dive`), all 7 waterfall stages (`L1`..`L7`),
and all 6 dynamically inferred vertical adaptation profiles.

Design invariants:
  - Python 3.12 standard library ONLY (zero third-party imports).
  - 100% subject-independent: never assumes an unstated industry.
  - Zero hardcoded concrete vendor model IDs: binds strictly to abstract
    `capability_tier` and `render_tier`, resolving runtime models exclusively
    from external `model_routing_config_v2.json`.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = SCRIPT_DIR.parent
DATA_DIR = WATERFALL_ROOT / "data" / "imports" / "enterprise_v2"

PLAYBOOKS_PATH = DATA_DIR / "skeleton_archetype_playbooks_v2.json"
MODEL_ROUTING_PATH = DATA_DIR / "model_routing_config_v2.json"
FIELD_LIBRARY_PATH = DATA_DIR / "field_library_v2.json"

SUPPORTED_CONTENT_TYPES: tuple[str, ...] = (
    "landing_page_sales",
    "main_service_page",
    "informational_blog",
    "technical_deep_dive",
)

SUPPORTED_VERTICAL_PROFILES: tuple[str, ...] = (
    "b2b_saas_devtools",
    "ecommerce_dtc",
    "regulated_ymyl_legal_medical_finance",
    "enterprise_b2b_services",
    "editorial_publisher_media",
    "general_commercial",
)

# Deterministic tie-break order (safety-critical regulated domains win ties).
VERTICAL_TIEBREAK_PRIORITY: dict[str, int] = {
    "regulated_ymyl_legal_medical_finance": 6,
    "b2b_saas_devtools": 5,
    "ecommerce_dtc": 4,
    "enterprise_b2b_services": 3,
    "editorial_publisher_media": 2,
    "general_commercial": 1,
}

CONTENT_TYPE_SYNONYMS: dict[str, str] = {
    "landing_page_sales": "landing_page_sales",
    "landing_page": "landing_page_sales",
    "sales_page": "landing_page_sales",
    "sales_landing_page": "landing_page_sales",
    "product_landing_page": "landing_page_sales",
    "pdp": "landing_page_sales",
    "main_service_page": "main_service_page",
    "service_page": "main_service_page",
    "service_hub": "main_service_page",
    "informational_blog": "informational_blog",
    "blog": "informational_blog",
    "blog_post": "informational_blog",
    "article": "informational_blog",
    "editorial": "informational_blog",
    "guide": "informational_blog",
    "pillar_guide": "informational_blog",
    "technical_deep_dive": "technical_deep_dive",
    "technical_guide": "technical_deep_dive",
    "documentation": "technical_deep_dive",
    "docs": "technical_deep_dive",
    "engineering_guide": "technical_deep_dive",
    "architecture_guide": "technical_deep_dive",
}

THINKING_EFFORT_ORDER: dict[str, int] = {
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
}
EFFORT_BY_RANK: dict[int, str] = {v: k for k, v in THINKING_EFFORT_ORDER.items()}
DEFAULT_BUDGET_BY_EFFORT: dict[str, int] = {
    "none": 0,
    "low": 1024,
    "medium": 4096,
    "high": 8192,
}

# Require at least one high-weight signal or >=2 corroborating medium signals
# before specializing away from the neutral `general_commercial` default.
MIN_VERTICAL_INFERENCE_SCORE = 2.0

# Tightened first-pass JSON & prose structural contracts reinforced in dynamic
# prompt overlays for high-impact v3.2 columns.
COLUMN_JSON_CONTRACT_HINTS: dict[str, str] = {
    "L2-902": (
        "Strict JSON keys: `summary`, `sub_queries` (>=5 strings), `items` (>=5 objects), "
        "`fan_out_coverage` (float >= 0.85), `confidence`."
    ),
    "L3-903": (
        "Strict JSON keys: `summary`, `items` (>=5 objects, each with `source_part`, "
        "`anchor_text`, relative `/slug` `href`, and `intent_bridge`), `confidence`."
    ),
    "L3-904": (
        "Strict JSON keys: `summary`, `headline` (<=12 words), `subheadline`, `primary_cta` "
        "(action verb + concrete deliverable), `secondary_cta`, `trust_proof`, `objection_microcopy`, "
        "`items` (>=3 hero slots), `confidence`."
    ),
    "L3-905": (
        "Strict JSON keys: `summary`, `core_offer`, `value_anchors` (>=3 items), "
        "`risk_reversal_guarantee`, `timeline_promise`, `pricing_framing`, `cta_ladder`, "
        "`items` (>=3 entries), `confidence`."
    ),
    "L4-901": (
        "Prose contract: <=16-word punchy first sentence (zero throat-clearing), verified number+unit "
        "and primary keyword in first 60 words, clear above-the-fold CTA/value promise."
    ),
    "L4-902": (
        "Prose contract: explicit practitioner analogy ('Think of ... like a ...' / 'Just as ...'), "
        "'Rule of thumb:' heuristic, explicit trade-offs, and >=2 contextual `[anchor](/slug)` links from L3-903."
    ),
    "L4-903": (
        "Prose contract: step-by-step methodology, Markdown comparison table (`| Criterion | ... |`), "
        "'Rule of thumb:' heuristic, and contextual internal links."
    ),
    "L4-904": (
        "Prose contract: worked numeric ROI/benchmark calculation (>=5 numbers with units, baseline vs after), "
        "concrete worked example, and explicit trade-offs."
    ),
    "L4-905": (
        "Prose contract: Markdown failure-mode & troubleshooting matrix plus dedicated 'When NOT to Use' "
        "decision section with honest limitations."
    ),
    "L4-906": (
        "Prose contract: benefit-first synthesis, numbered next-step checklist/scorecard, and specific "
        "action+deliverable CTA (zero vague 'Learn More' or 'Click Here')."
    ),
    "L4-907": (
        "Strict JSON keys: `summary`, `items` (10-15 Q&A objects, each with `question`, "
        "`answer`, `grounded_in` citing Parts 01-06 `L4-901`..`L4-906`, and `fan_out_subquery_covered`), `confidence`."
    ),
    "L4-908": (
        "Strict JSON keys: `summary`, `items` (>=5 objects each with `cta_context`, `microcopy` "
        "8-20 words of concrete risk reversal/pricing/guarantee assurance, `objection_resolved`), `confidence`."
    ),
    "L4-910": (
        "Strict JSON keys: `summary`, `json_ld` (`@context` + `@graph` array of active 2026 entity types "
        "with unique `@id`; zero retired FAQPage/HowTo `@type`), `items`, `confidence`."
    ),
}

_PLAYBOOKS_CACHE: dict[str, Any] | None = None
_ROUTING_CACHE: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------
def load_playbooks(
    path: Path | str | None = None, *, force_reload: bool = False
) -> dict[str, Any]:
    """Load `skeleton_archetype_playbooks_v2.json` from disk (cached by default)."""
    global _PLAYBOOKS_CACHE
    target = Path(path) if path is not None else PLAYBOOKS_PATH
    if path is None and _PLAYBOOKS_CACHE is not None and not force_reload:
        return _PLAYBOOKS_CACHE

    data = json.loads(target.read_text(encoding="utf-8"))
    if path is None:
        _PLAYBOOKS_CACHE = data
    return data


def load_routing_config(
    path: Path | str | None = None, *, force_reload: bool = False
) -> dict[str, Any]:
    """Load `model_routing_config_v2.json` from disk (cached by default)."""
    global _ROUTING_CACHE
    target = Path(path) if path is not None else MODEL_ROUTING_PATH
    if path is None and _ROUTING_CACHE is not None and not force_reload:
        return _ROUTING_CACHE

    data = json.loads(target.read_text(encoding="utf-8"))
    if path is None:
        _ROUTING_CACHE = data
    return data


# ---------------------------------------------------------------------------
# Normalization & matching helpers
# ---------------------------------------------------------------------------
def _normalize_content_type(content_type: str | None) -> str:
    raw = str(content_type or "").strip().lower()
    if not raw:
        return "informational_blog"
    slug = re.sub(r"[\s\-/]+", "_", raw)
    if slug in CONTENT_TYPE_SYNONYMS:
        return CONTENT_TYPE_SYNONYMS[slug]
    for key, canonical in CONTENT_TYPE_SYNONYMS.items():
        if key in slug:
            return canonical
    return "informational_blog"


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        clean = str(item).strip()
        if not clean:
            continue
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            out.append(clean)
    return out


def _normalize_topics(
    topics: list[str] | tuple[str, ...] | str | dict[str, Any] | None,
) -> list[str]:
    if topics is None:
        return []
    if isinstance(topics, dict):
        collected: list[str] = []
        primary = topics.get("primary_topic")
        if primary:
            collected.append(str(primary).strip())
        sub = topics.get("topics")
        if isinstance(sub, (list, tuple)):
            collected.extend(str(item).strip() for item in sub if str(item).strip())
        elif isinstance(sub, str) and sub.strip():
            collected.extend(
                part.strip() for part in re.split(r"[,;\n|]+", sub) if part.strip()
            )
        outcome = topics.get("desired_outcome")
        if outcome:
            collected.append(str(outcome).strip())
        notes = topics.get("source_notes")
        if notes:
            collected.append(str(notes).strip())
        return _dedupe_preserve_order(collected)
    if isinstance(topics, str):
        return _dedupe_preserve_order(
            [part.strip() for part in re.split(r"[,;\n|]+", topics) if part.strip()]
        )
    return _dedupe_preserve_order([str(item).strip() for item in topics if str(item).strip()])


def _term_present(text: str, term: str) -> bool:
    if not text or not term:
        return False
    pattern = r"(?<!\w)" + re.escape(term.lower()) + r"(?!\w)"
    return re.search(pattern, text) is not None


def _resolve_stage_label(field_def: dict[str, Any]) -> str:
    level = field_def.get("waterfall_level")
    if isinstance(level, int) and 1 <= level <= 7:
        return f"L{level}"
    if isinstance(level, str):
        digits = re.sub(r"\D+", "", level)
        if digits and 1 <= int(digits) <= 7:
            return f"L{int(digits)}"
    fid = str(field_def.get("field_id") or "")
    m = re.match(r"^(L[1-7])-", fid)
    if m:
        return m.group(1)
    return "L4"


def _clamp(value: float, low: float, high: float) -> float:
    return round(max(low, min(high, value)), 3)


def _resolve_tier_name(raw_tier: str | None, routing_config: dict[str, Any]) -> str:
    tiers = routing_config.get("tiers") or routing_config.get("aliases") or {}
    tier_aliases = routing_config.get("tier_aliases") or {}
    name = str(raw_tier or "").strip()
    if name in tiers:
        return name
    if name in tier_aliases and tier_aliases[name] in tiers:
        return tier_aliases[name]
    return "extractor_tier" if "extractor_tier" in tiers else next(iter(tiers.keys()))


# ---------------------------------------------------------------------------
# Public API #1: infer_row_playbook
# ---------------------------------------------------------------------------
def infer_row_playbook(
    site_description: str = "",
    content_type: str = "informational_blog",
    keyword: str = "",
    topics: list[str] | tuple[str, ...] | str | dict[str, Any] | None = None,
    *,
    playbooks: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Dynamically infer the subject-independent row playbook by combining:
      1. The canonical `content_type_profile` archetype playbook (`L1`..`L7`), and
      2. The highest-signal vertical adaptation profile inferred purely from
         `site_description`, `keyword`, and `topics` (defaulting cleanly to
         `general_commercial` when no specialized domain signals appear).
    """
    pb_data = playbooks if playbooks is not None else load_playbooks()
    canonical_ct = _normalize_content_type(content_type)
    archetype_map = pb_data.get("archetype_playbooks", {})
    archetype = archetype_map.get(canonical_ct) or archetype_map["informational_blog"]

    site_desc_clean = str(site_description or "").strip()
    keyword_clean = str(keyword or "").strip()
    topics_list = _normalize_topics(topics)
    topics_joined = " ".join(topics_list)

    desc_low = site_desc_clean.lower()
    kw_low = keyword_clean.lower()
    topics_low = topics_joined.lower()

    vertical_profiles = pb_data.get("vertical_adaptation_profiles", {})
    scores: dict[str, float] = {}
    matched_by_vertical: dict[str, list[str]] = {}

    for vkey in SUPPORTED_VERTICAL_PROFILES:
        vprof = vertical_profiles.get(vkey)
        if not isinstance(vprof, dict):
            continue
        signals = vprof.get("inference_signals") or {}
        high_kws = signals.get("high_weight_keywords") or []
        med_kws = signals.get("medium_weight_keywords") or []
        phrases = signals.get("phrase_patterns") or []

        v_score = 0.0
        matches: list[str] = []

        for term in phrases:
            hit = False
            if _term_present(desc_low, term):
                v_score += 3.5
                hit = True
            if _term_present(kw_low, term):
                v_score += 2.5
                hit = True
            if _term_present(topics_low, term):
                v_score += 1.8
                hit = True
            if hit:
                matches.append(f"phrase:{term}")

        for term in high_kws:
            hit = False
            if _term_present(desc_low, term):
                v_score += 3.0
                hit = True
            if _term_present(kw_low, term):
                v_score += 2.2
                hit = True
            if _term_present(topics_low, term):
                v_score += 1.6
                hit = True
            if hit:
                matches.append(f"high:{term}")

        for term in med_kws:
            hit = False
            if _term_present(desc_low, term):
                v_score += 1.4
                hit = True
            if _term_present(kw_low, term):
                v_score += 1.0
                hit = True
            if _term_present(topics_low, term):
                v_score += 0.7
                hit = True
            if hit:
                matches.append(f"med:{term}")

        scores[vkey] = round(v_score, 2)
        matched_by_vertical[vkey] = _dedupe_preserve_order(matches)

    best_vertical = "general_commercial"
    best_score = 0.0
    for vkey, sc in scores.items():
        if sc < MIN_VERTICAL_INFERENCE_SCORE:
            continue
        if sc > best_score or (
            sc == best_score
            and VERTICAL_TIEBREAK_PRIORITY.get(vkey, 0)
            > VERTICAL_TIEBREAK_PRIORITY.get(best_vertical, 0)
        ):
            best_vertical = vkey
            best_score = sc

    if best_vertical == "general_commercial":
        confidence = 0.65
    else:
        sorted_scores = sorted(scores.values(), reverse=True)
        runner_up = sorted_scores[1] if len(sorted_scores) > 1 else 0.0
        margin = max(0.0, best_score - runner_up)
        confidence = _clamp(0.66 + min(0.24, best_score * 0.025) + min(0.09, margin * 0.015), 0.65, 0.99)

    vprof_selected = vertical_profiles[best_vertical]
    v_routing = copy.deepcopy(vprof_selected.get("row_routing_hint") or {})
    a_routing = copy.deepcopy(archetype.get("default_row_routing_hint") or {})

    v_effort_rank = THINKING_EFFORT_ORDER.get(str(v_routing.get("thinking_intensity", "medium")), 2)
    a_effort_rank = THINKING_EFFORT_ORDER.get(str(a_routing.get("thinking_intensity", "medium")), 2)
    merged_effort = EFFORT_BY_RANK[max(v_effort_rank, a_effort_rank)]

    merged_temp_adj = _clamp(
        float(v_routing.get("temperature_adjustment", 0.0))
        + float(a_routing.get("temperature_delta", 0.0)),
        -0.25,
        0.15,
    )

    is_ymyl = bool(v_routing.get("is_regulated_ymyl", best_vertical == "regulated_ymyl_legal_medical_finance"))
    if is_ymyl:
        preferred_council = v_routing.get("preferred_council_preset") or "mix_reasoning_writer_judge"
    elif canonical_ct == "landing_page_sales" or best_vertical == "ecommerce_dtc":
        preferred_council = a_routing.get("preferred_council_preset") or v_routing.get("preferred_council_preset")
    else:
        preferred_council = v_routing.get("preferred_council_preset") or a_routing.get("preferred_council_preset")

    merged_row_routing_hint: dict[str, Any] = {
        "preferred_reasoning_tier": v_routing.get("preferred_reasoning_tier", "reasoning_tier"),
        "preferred_writer_tier": v_routing.get("preferred_writer_tier", "writer_tier"),
        "preferred_judge_tier": v_routing.get("preferred_judge_tier", "judge_tier"),
        "preferred_council_preset": preferred_council or "mix_reasoning_writer_judge",
        "is_regulated_ymyl": is_ymyl,
        "thinking_intensity": merged_effort,
        "thinking_budget_multiplier": float(v_routing.get("thinking_budget_multiplier", 1.0)),
        "escalate_high_stakes_stages": list(v_routing.get("escalate_high_stakes_stages") or ["L2", "L4"]),
        "temperature_adjustment": merged_temp_adj,
        "rationale": (
            f"Combined '{canonical_ct}' archetype with inferred vertical '{best_vertical}': "
            f"{v_routing.get('rationale', 'Balanced subject-independent tier routing.')}"
        ),
    }

    return {
        "playbook_version": pb_data.get("schema_version", "enterprise_v3_skeleton_playbooks_3.0"),
        "subject_independent": True,
        "content_type_profile": canonical_ct,
        "content_type_raw": str(content_type or ""),
        "inferred_vertical": best_vertical,
        "inferred_vertical_display_name": vprof_selected.get("display_name", best_vertical),
        "is_regulated_ymyl": is_ymyl,
        "inference_confidence": confidence,
        "matched_signals": matched_by_vertical.get(best_vertical, []),
        "vertical_scores": scores,
        "universal_guardrails": copy.deepcopy(pb_data.get("universal_guardrails") or {}),
        "archetype": copy.deepcopy(archetype),
        "vertical": {
            "vertical_key": best_vertical,
            "display_name": vprof_selected.get("display_name", best_vertical),
            "description": vprof_selected.get("description", ""),
            "audience_and_register": copy.deepcopy(vprof_selected.get("audience_and_register") or {}),
            "proof_and_evidence_standards": list(vprof_selected.get("proof_and_evidence_standards") or []),
            "compliance_guardrails": list(vprof_selected.get("compliance_guardrails") or []),
            "visual_and_media_cues": copy.deepcopy(vprof_selected.get("visual_and_media_cues") or {}),
            "system_instruction_overlay": copy.deepcopy(vprof_selected.get("system_instruction_overlay") or {}),
            "dynamic_prompt_overlay": copy.deepcopy(vprof_selected.get("dynamic_prompt_overlay") or {}),
        },
        "row_routing_hint": merged_row_routing_hint,
        "row_context_summary": {
            "site_description_excerpt": site_desc_clean[:280],
            "keyword": keyword_clean,
            "topics": topics_list,
        },
    }


# ---------------------------------------------------------------------------
# Per-(row, column) capability-tier & thinking hint synthesis
# ---------------------------------------------------------------------------
def _compute_row_model_hint(
    field_def: dict[str, Any],
    stage: str,
    row_playbook: dict[str, Any],
    stage_spec: dict[str, Any],
    routing_config: dict[str, Any],
) -> dict[str, Any]:
    fid = str(field_def.get("field_id") or "UNKNOWN")
    field_mode = str(field_def.get("field_mode") or "derived")
    exec_cfg = field_def.get("execution_config") or {}
    tiers = routing_config.get("tiers") or routing_config.get("aliases") or {}
    council_presets = routing_config.get("council_mix_presets") or {}

    raw_tier = exec_cfg.get("capability_tier") or exec_cfg.get("model_alias") or "extractor_tier"
    base_tier = _resolve_tier_name(raw_tier, routing_config)
    tier_spec = tiers[base_tier]

    raw_render_tier = exec_cfg.get("render_tier")
    render_tier: str | None = (
        _resolve_tier_name(raw_render_tier, routing_config)
        if raw_render_tier
        else None
    )

    is_deterministic = (
        base_tier == "deterministic_tool_tier"
        or field_mode == "deterministic_tool"
        or (stage == "L1" and field_mode == "input")
    )

    if is_deterministic:
        det_spec = tiers.get("deterministic_tool_tier", tier_spec)
        return {
            "field_id": fid,
            "stage": stage,
            "modality": det_spec.get("modality", "deterministic_tool"),
            "base_capability_tier": base_tier,
            "recommended_capability_tier": "deterministic_tool_tier",
            "render_tier": None,
            "recommended_model_id": det_spec.get("primary", "python_stdlib_tool"),
            "fallback_model_id": det_spec.get("fallback", "python_stdlib_tool"),
            "recommended_temperature": 0.0,
            "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"},
            "council_recommendation": {
                "recommended": False,
                "trigger_mode": "escalation_only",
                "preset": None,
                "reason": "deterministic_tool_no_llm",
            },
            "render_model_hint": None,
            "adaptation_reason": "deterministic_tool_zero_llm",
        }

    modality = str(tier_spec.get("modality") or "text")
    base_temp = (
        float(exec_cfg["temperature"])
        if exec_cfg.get("temperature") is not None
        else float(tier_spec.get("temperature", 0.2))
    )
    base_thinking = copy.deepcopy(
        exec_cfg.get("thinking")
        or tier_spec.get("thinking")
        or {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"}
    )

    row_hint = row_playbook.get("row_routing_hint") or {}
    stage_hint = stage_spec.get("stage_routing_hint") or {}
    inferred_vertical = str(row_playbook.get("inferred_vertical") or "general_commercial")
    content_type = str(row_playbook.get("content_type_profile") or "informational_blog")
    is_ymyl = bool(row_hint.get("is_regulated_ymyl", False))
    escalate_stages = set(row_hint.get("escalate_high_stakes_stages") or [])
    budget_mult = float(row_hint.get("thinking_budget_multiplier", 1.0))

    existing_council = exec_cfg.get("council_deliberation") or {}
    escalation_eligible = bool(existing_council.get("escalation_eligible", False))

    rec_tier = base_tier
    rec_temp = base_temp
    rec_thinking = copy.deepcopy(base_thinking)
    reasons: list[str] = []

    if base_tier == "reasoning_tier":
        rec_tier = _resolve_tier_name(row_hint.get("preferred_reasoning_tier", "reasoning_tier"), routing_config)
        reasons.append(f"reasoning_profile:{inferred_vertical}")
    elif base_tier == "writer_tier":
        rec_tier = _resolve_tier_name(row_hint.get("preferred_writer_tier", "writer_tier"), routing_config)
        reasons.append(f"writer_profile:{inferred_vertical}/{content_type}")
    elif base_tier == "judge_tier":
        rec_tier = _resolve_tier_name(row_hint.get("preferred_judge_tier", "judge_tier"), routing_config)
        rec_temp = 0.0
        reasons.append(f"judge_profile:{inferred_vertical}")
    elif base_tier == "extractor_tier" and is_ymyl and fid == "L4-910":
        rec_tier = "reasoning_tier"
        reasons.append("ymyl_high_stakes_schema_tier_upgrade")
    else:
        reasons.append(f"tier_preserved:{base_tier}")

    rec_tier_spec = tiers[rec_tier]

    if base_tier != "judge_tier":
        temp_delta = float(row_hint.get("temperature_adjustment", 0.0)) + float(
            stage_hint.get("temperature_delta", 0.0)
        )
        rec_temp = _clamp(base_temp + temp_delta, 0.0, 0.85)

    # Calibrate thinking intensity & token budget
    base_rank = THINKING_EFFORT_ORDER.get(str(rec_thinking.get("reasoning_effort", "none")), 0)
    target_rank = base_rank
    if stage in escalate_stages and (
        escalation_eligible or rec_tier in ("reasoning_tier", "writer_tier", "judge_tier")
    ):
        row_effort_rank = THINKING_EFFORT_ORDER.get(str(row_hint.get("thinking_intensity", "medium")), 2)
        stage_effort_rank = THINKING_EFFORT_ORDER.get(str(stage_hint.get("thinking_intensity", "medium")), 2)
        target_rank = max(base_rank, min(3, max(row_effort_rank, stage_effort_rank)))
        if target_rank > base_rank:
            reasons.append(f"thinking_escalated:{EFFORT_BY_RANK[base_rank]}->{EFFORT_BY_RANK[target_rank]}")

    if target_rank >= 2 or rec_thinking.get("enabled"):
        eff = EFFORT_BY_RANK[max(1, target_rank)]
        base_budget = int(rec_thinking.get("budget_tokens") or DEFAULT_BUDGET_BY_EFFORT[eff])
        scaled_budget = int(round(max(base_budget, DEFAULT_BUDGET_BY_EFFORT[eff]) * budget_mult))
        scaled_budget = max(1024, min(16384, scaled_budget))
        rec_thinking = {
            "enabled": True,
            "budget_tokens": scaled_budget,
            "reasoning_effort": eff,
        }

    # Escalation-only council recommendation:
    # Single-model by default; recommend escalation only when regulated YMYL on an escalation_eligible column.
    default_preset = str(
        existing_council.get("council_preset")
        or stage_hint.get("prefer_council_preset")
        or row_hint.get("preferred_council_preset")
        or "mix_reasoning_writer_judge"
    )
    if default_preset not in council_presets:
        default_preset = "mix_reasoning_writer_judge"

    if is_ymyl and escalation_eligible and stage in escalate_stages:
        council_recommended = True
        council_preset: str | None = default_preset
        council_reason = f"escalation_only_ymyl_{stage}_{fid}"
    else:
        council_recommended = False
        council_preset = default_preset if escalation_eligible else None
        council_reason = "single_model_default_escalation_only"

    # Resolve multimodal render_tier dynamically from external routing_config
    render_model_hint: dict[str, Any] | None = None
    if render_tier and render_tier in tiers:
        r_spec = tiers[render_tier]
        render_model_hint = {
            "render_tier": render_tier,
            "modality": r_spec.get("modality"),
            "provider": r_spec.get("provider"),
            "primary_render_model": r_spec.get("render_model"),
            "fallback_render_model": r_spec.get("fallback_render_model"),
            "min_resolution": r_spec.get("min_resolution"),
            "floor_resolution": r_spec.get("floor_resolution"),
            "default_resolution": r_spec.get("default_resolution"),
            "loudness_target_lufs": r_spec.get("loudness_target_lufs"),
        }
        render_model_hint = {k: v for k, v in render_model_hint.items() if v is not None}

    return {
        "field_id": fid,
        "stage": stage,
        "modality": modality,
        "base_capability_tier": base_tier,
        "recommended_capability_tier": rec_tier,
        "render_tier": render_tier,
        "recommended_model_id": rec_tier_spec.get("primary"),
        "fallback_model_id": rec_tier_spec.get("fallback"),
        "recommended_temperature": rec_temp,
        "thinking": rec_thinking,
        "council_recommendation": {
            "recommended": council_recommended,
            "trigger_mode": "escalation_only",
            "escalation_eligible": escalation_eligible,
            "preset": council_preset,
            "reason": council_reason,
        },
        "render_model_hint": render_model_hint,
        "adaptation_reason": "; ".join(reasons) if reasons else "baseline_tier_routing",
    }


# ---------------------------------------------------------------------------
# Public API #2: enrich_column_skeleton_for_row
# ---------------------------------------------------------------------------
def enrich_column_skeleton_for_row(
    field_def: dict[str, Any],
    row_playbook: dict[str, Any],
    site_dna: dict[str, Any] | None = None,
    *,
    playbooks: dict[str, Any] | None = None,
    routing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Produce dynamic per-(row, column) skeleton enrichment overlays without
    mutating `field_def` or disturbing `{{...}}` template placeholders.

    Returns:
      {
        "field_id": ...,
        "field_name": ...,
        "stage": "L1".."L7",
        "content_type_profile": ...,
        "inferred_vertical": ...,
        "adapted_system_instruction_overlay": {...},
        "adapted_dynamic_prompt_overlay": {...},
        "row_model_hint": {...}
      }
    """
    pb_data = playbooks if playbooks is not None else load_playbooks()
    rt_cfg = routing_config if routing_config is not None else load_routing_config()

    fid = str(field_def.get("field_id") or "UNKNOWN")
    fname = str(field_def.get("field_name") or "unknown_field")
    stage = _resolve_stage_label(field_def)

    content_type = str(row_playbook.get("content_type_profile") or "informational_blog")
    inferred_vertical = str(row_playbook.get("inferred_vertical") or "general_commercial")

    archetype = row_playbook.get("archetype") or (pb_data.get("archetype_playbooks") or {}).get(content_type, {})
    stages_map = archetype.get("stages") or {}
    stage_spec = stages_map.get(stage) or stages_map.get("L4") or {}
    stage_si = stage_spec.get("system_instruction_overlay") or {}
    stage_dp = stage_spec.get("dynamic_prompt_overlay") or {}

    vertical = row_playbook.get("vertical") or {}
    v_si = vertical.get("system_instruction_overlay") or {}
    v_dp = vertical.get("dynamic_prompt_overlay") or {}
    v_aud = vertical.get("audience_and_register") or {}
    v_vis = vertical.get("visual_and_media_cues") or {}

    col_override = (pb_data.get("column_focus_overrides") or {}).get(fid) or {}
    universal = row_playbook.get("universal_guardrails") or pb_data.get("universal_guardrails") or {}

    dna = site_dna if isinstance(site_dna, dict) else {}
    dna_vertical = str(dna.get("inferred_subject_vertical") or "").strip()
    dna_si_dir = str(dna.get("adapted_system_directive") or "").strip()
    dna_dp_framing = str(dna.get("adapted_prompt_framing") or "").strip()
    dna_voice = str(dna.get("brand_voice_and_persona") or "").strip()
    dna_visual = str(dna.get("visual_style_seed") or "").strip()
    dna_compliance = [
        str(x).strip()
        for x in (dna.get("compliance_guardrails") or [])
        if str(x).strip()
    ]

    must_do = _dedupe_preserve_order(
        list(stage_si.get("must_do") or [])
        + list(v_si.get("must_do") or [])
        + list(col_override.get("must_do") or [])
    )
    must_not_do = _dedupe_preserve_order(
        list(stage_si.get("must_not_do") or [])
        + list(v_si.get("must_not_do") or [])
        + list(archetype.get("prohibited_patterns") or [])
    )
    compliance_guardrails = _dedupe_preserve_order(
        list(vertical.get("compliance_guardrails") or []) + dna_compliance
    )

    adapted_system_instruction_overlay: dict[str, Any] = {
        "field_id": fid,
        "stage": stage,
        "content_type_profile": content_type,
        "inferred_vertical": inferred_vertical,
        "site_dna_vertical": dna_vertical or vertical.get("display_name", inferred_vertical),
        "archetype_global_directive": archetype.get("global_system_directive", ""),
        "archetype_stage_directive": stage_si.get("directive", ""),
        "vertical_directive": v_si.get("vertical_directive", ""),
        "site_dna_directive": dna_si_dir,
        "brand_voice_and_persona": dna_voice or v_aud.get("voice_register", ""),
        "terminology_guidance": v_aud.get("terminology_guidance", ""),
        "quality_focus": stage_si.get("quality_focus", ""),
        "must_do": must_do,
        "must_not_do": must_not_do,
        "proof_and_evidence_standards": list(vertical.get("proof_and_evidence_standards") or []),
        "compliance_guardrails": compliance_guardrails,
        "schema_types_2026": list(archetype.get("schema_types_2026") or []),
        "retired_schema_ban": list(universal.get("retired_schema_ban") or ["FAQPage", "HowTo"]),
        "subject_independence_guard": universal.get("subject_independence_mandate", ""),
    }

    emphasis_checklist = _dedupe_preserve_order(
        list(stage_dp.get("emphasis_checklist") or [])
        + ([col_override["prompt_note"]] if col_override.get("prompt_note") else [])
    )
    evidence_prompts = list(v_dp.get("evidence_prompts") or [])
    visual_seed = dna_visual or v_vis.get("aesthetic_direction", "")

    addendum_lines: list[str] = [
        f"DYNAMIC PLAYBOOK OVERLAY ({content_type} | {inferred_vertical} | {stage}:{fid}):",
        f"- Stage Goal: {stage_spec.get('stage_goal', '')}",
        f"- Archetype Framing: {stage_dp.get('framing_prefix', '')}",
        f"- Vertical Framing: {v_dp.get('framing_guidance', '')}",
    ]
    if dna_dp_framing:
        addendum_lines.append(f"- Site-DNA Framing (L1-905): {dna_dp_framing}")
    if emphasis_checklist:
        addendum_lines.append("- Priority Checks: " + "; ".join(emphasis_checklist))
    if stage == "L5" and visual_seed:
        addendum_lines.append(f"- Visual/Audio Direction: {visual_seed} | Audio: {v_vis.get('audio_voice_tone', '')}")
    contract_notes_parts = [
        str(stage_dp.get("output_contract_notes") or "").strip(),
        COLUMN_JSON_CONTRACT_HINTS.get(fid, ""),
    ]
    merged_contract_notes = " ".join(p for p in contract_notes_parts if p)

    if merged_contract_notes:
        addendum_lines.append(f"- Output Contract: {merged_contract_notes}")

    adapted_dynamic_prompt_overlay: dict[str, Any] = {
        "field_id": fid,
        "stage": stage,
        "framing_prefix": stage_dp.get("framing_prefix", ""),
        "archetype_global_prompt_directive": archetype.get("global_prompt_directive", ""),
        "vertical_framing_guidance": v_dp.get("framing_guidance", ""),
        "site_dna_prompt_framing": dna_dp_framing,
        "emphasis_checklist": emphasis_checklist,
        "evidence_prompts": evidence_prompts,
        "visual_style_seed": visual_seed if stage == "L5" else "",
        "audio_voice_tone": v_vis.get("audio_voice_tone", "") if stage == "L5" else "",
        "output_contract_notes": merged_contract_notes,
        "prompt_addendum_text": "\n".join(addendum_lines),
    }

    row_model_hint = _compute_row_model_hint(
        field_def=field_def,
        stage=stage,
        row_playbook=row_playbook,
        stage_spec=stage_spec,
        routing_config=rt_cfg,
    )

    return {
        "field_id": fid,
        "field_name": fname,
        "stage": stage,
        "content_type_profile": content_type,
        "inferred_vertical": inferred_vertical,
        "adapted_system_instruction_overlay": adapted_system_instruction_overlay,
        "adapted_dynamic_prompt_overlay": adapted_dynamic_prompt_overlay,
        "row_model_hint": row_model_hint,
    }


def apply_playbook_overlay_to_skeleton(
    field_def: dict[str, Any],
    row_playbook: dict[str, Any],
    site_dna: dict[str, Any] | None = None,
    *,
    playbooks: dict[str, Any] | None = None,
    routing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Non-mutating convenience helper returning a deep-copied `field_def` enriched
    with `system_instruction.dynamic_playbook_overlay`, `dynamic_prompt_with_playbook`,
    and `row_model_hint` while preserving all `{{...}}` slots intact.
    """
    enrichment = enrich_column_skeleton_for_row(
        field_def=field_def,
        row_playbook=row_playbook,
        site_dna=site_dna,
        playbooks=playbooks,
        routing_config=routing_config,
    )
    cloned = copy.deepcopy(field_def)
    raw_si = cloned.get("system_instruction")
    if not isinstance(raw_si, dict):
        raw_si = {"objective": str(raw_si or "")}
    raw_si["dynamic_playbook_overlay"] = enrichment["adapted_system_instruction_overlay"]
    cloned["system_instruction"] = raw_si

    base_dp = str(cloned.get("dynamic_prompt") or "")
    addendum = enrichment["adapted_dynamic_prompt_overlay"]["prompt_addendum_text"]
    cloned["dynamic_prompt_with_playbook"] = (
        f"{base_dp}\n\n{addendum}" if base_dp else addendum
    )
    cloned["row_model_hint"] = enrichment["row_model_hint"]
    return cloned


# ---------------------------------------------------------------------------
# CLI self-test & inspection
# ---------------------------------------------------------------------------
def _run_self_test() -> int:
    pb = load_playbooks(force_reload=True)
    rt = load_routing_config(force_reload=True)
    fields = json.loads(FIELD_LIBRARY_PATH.read_text(encoding="utf-8"))
    active_fields = [f for f in fields if f.get("is_active", True)]

    assert pb.get("subject_independent") is True
    assert set(pb["archetype_playbooks"].keys()) == set(SUPPORTED_CONTENT_TYPES)
    assert set(pb["vertical_adaptation_profiles"].keys()) == set(SUPPORTED_VERTICAL_PROFILES)
    for ct, arch in pb["archetype_playbooks"].items():
        assert set(arch["stages"].keys()) == {"L1", "L2", "L3", "L4", "L5", "L6", "L7"}, ct

    # Assert zero hardcoded vendor model IDs in playbooks JSON
    pb_text = PLAYBOOKS_PATH.read_text(encoding="utf-8")
    forbidden_re = re.compile(r"\b(?:claude-|elevenlabs-|gpt-[0-9]|glm-[0-9])\b", re.IGNORECASE)
    assert not forbidden_re.findall(pb_text), f"Hardcoded model found in playbooks: {forbidden_re.findall(pb_text)}"

    samples = [
        (
            "Cloud-native PostgreSQL & GraphQL API observability platform for Kubernetes engineering teams.",
            "technical_deep_dive",
            "kubernetes graphql telemetry",
            ["OpenTelemetry tracing", "p99 latency", "zero-downtime migration"],
            "b2b_saas_devtools",
        ),
        (
            "Direct-to-consumer Shopify skincare storefront with clinical hydration bundles and free 30-day returns.",
            "landing_page_sales",
            "ceramide barrier repair serum",
            ["sizing & usage", "before after durability", "same-day shipping cutoff"],
            "ecommerce_dtc",
        ),
        (
            "Board-certified telehealth clinic and HIPAA-compliant patient advisory portal for chronic care.",
            "main_service_page",
            "telehealth endocrinology consultation",
            ["insurance coverage", "physician credentials", "clinical disclaimers"],
            "regulated_ymyl_legal_medical_finance",
        ),
        (
            "Enterprise B2B supply chain consulting firm delivering fixed-scope SOW audits and SLA governance.",
            "main_service_page",
            "enterprise supply chain optimization consulting",
            ["RFP evaluation", "retainer pricing", "onboarding milestones"],
            "enterprise_b2b_services",
        ),
        (
            "Independent trade publication and weekly research newsletter publishing benchmark studies and buyers guides.",
            "informational_blog",
            "annual battery efficiency benchmark study",
            ["testing methodology", "editorial independence", "data analysis"],
            "editorial_publisher_media",
        ),
        (
            "Neighborhood botanical terrarium workshop hosting weekend classes and custom glass arrangements.",
            "landing_page_sales",
            "custom glass terrarium workshop",
            ["weekend schedule", "gift certificates"],
            "general_commercial",
        ),
    ]

    tiers = rt.get("tiers") or rt.get("aliases") or {}
    valid_models: set[str] = set()
    for spec in tiers.values():
        if spec.get("primary"):
            valid_models.add(spec["primary"])
        if spec.get("fallback"):
            valid_models.add(spec["fallback"])
        for c in spec.get("candidate_pool") or []:
            valid_models.add(c)
    valid_presets = set((rt.get("council_mix_presets") or {}).keys())

    for desc, ct, kw, topics, expected_v in samples:
        rp = infer_row_playbook(desc, ct, kw, topics, playbooks=pb)
        assert rp["inferred_vertical"] == expected_v, (
            f"Expected {expected_v}, got {rp['inferred_vertical']} (scores={rp['vertical_scores']})"
        )
        sample_dna = {
            "inferred_subject_vertical": rp["inferred_vertical_display_name"],
            "is_regulated_ymyl": rp["is_regulated_ymyl"],
            "adapted_system_directive": f"Stay strictly grounded in: {desc}",
            "adapted_prompt_framing": f"Focus on '{kw}' and {topics}",
            "brand_voice_and_persona": "Domain-authentic specialist",
            "compliance_guardrails": ["Verify every claim strictly from row context."],
            "visual_style_seed": f"Editorial visual style tailored to {kw}",
        }
        for fdef in active_fields:
            enriched = enrich_column_skeleton_for_row(
                fdef, rp, sample_dna, playbooks=pb, routing_config=rt
            )
            assert "adapted_system_instruction_overlay" in enriched
            assert "adapted_dynamic_prompt_overlay" in enriched
            assert "row_model_hint" in enriched
            rmh = enriched["row_model_hint"]
            assert rmh["recommended_model_id"] in valid_models, rmh
            assert rmh["fallback_model_id"] in valid_models, rmh
            preset = rmh["council_recommendation"]["preset"]
            if preset is not None:
                assert preset in valid_presets, preset

    print(
        json.dumps(
            {
                "status": "OK",
                "playbook_version": pb["schema_version"],
                "content_types_verified": len(SUPPORTED_CONTENT_TYPES),
                "vertical_profiles_verified": len(SUPPORTED_VERTICAL_PROFILES),
                "active_columns_verified_per_vertical": len(active_fields),
                "total_row_column_pairs_verified": len(samples) * len(active_fields),
            },
            indent=2,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Enterprise Waterfall v3.0 Subject-Independent Skeleton Playbook Loader"
    )
    parser.add_argument("--self-test", action="store_true", help="Run full self-test across all 6 verticals x active columns")
    parser.add_argument("--site-description", default="", help="Row overall_site_description")
    parser.add_argument("--content-type", default="informational_blog", help="Row content_type_profile")
    parser.add_argument("--keyword", default="", help="Row main keyword")
    parser.add_argument("--topics", default="", help="Comma-separated topics")
    parser.add_argument("--field-id", default="L4-901", help="Field ID to enrich when inspecting")
    args = parser.parse_args(argv)

    if args.self_test:
        return _run_self_test()

    rp = infer_row_playbook(
        site_description=args.site_description,
        content_type=args.content_type,
        keyword=args.keyword,
        topics=args.topics,
    )
    fields = json.loads(FIELD_LIBRARY_PATH.read_text(encoding="utf-8"))
    by_id = {f["field_id"]: f for f in fields}
    fdef = by_id.get(args.field_id) or next(f for f in fields if f.get("is_active", True))
    enriched = enrich_column_skeleton_for_row(fdef, rp, site_dna=None)
    print(
        json.dumps(
            {
                "row_playbook_summary": {
                    k: rp[k]
                    for k in (
                        "content_type_profile",
                        "inferred_vertical",
                        "is_regulated_ymyl",
                        "inference_confidence",
                        "matched_signals",
                        "row_routing_hint",
                    )
                },
                "column_enrichment": enriched,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
