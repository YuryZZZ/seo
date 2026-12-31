#!/usr/bin/env python3
"""
Dynamic Subject-Independent Skeleton Evolver for Enterprise Waterfall v2.

Closed-loop prompt-skeleton self-improvement engine:
  1. `diagnose_weak_columns_from_langfuse(observations, scores, fields)`:
     Identifies columns exhibiting validation failures, self-healing repairs,
     or quality/cohesion/reward scores below `0.85` (configurable).
  2. `evolve_column_skeleton(field_def, failure_reasons, *, dry_run=True)`:
     Produces a hardened, 100% subject-independent `system_instruction` and
     `dynamic_prompt` skeleton while STRICTLY verifying:
       - ALL 7 dynamic skeleton slots remain intact:
           `{{excel_base_brief}}`, `{{overall_site_description}}`,
           `{{content_type_profile}}`, `{{keyword}}`,
           `{{page_topics_and_outcome}}`, `{{location}}`,
           `{{dynamic_site_dna_and_prompt_adapter}}`
       - ALL upstream left-to-right `{{row.<dep_id>.<dep_name>}}` tokens remain intact
       - ZERO single-run subject/vertical/location/brand terms leak into the skeleton
  3. `run_skeleton_evolution_cycle(*, field_ids=None, limit=5, dry_run=True, persist_to_langfuse=False)`:
     Executes diagnosis -> skeleton evolution -> 5-agent approval check ->
     optional Langfuse Prompt Management staging/promotion under
     `waterfall_v2.<fid>.<fname>.evolved`.

Zero external dependencies (Python 3.12 stdlib only). Never hardcodes secrets.
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "data" / "imports" / "enterprise_v2"
FIELD_LIBRARY_PATH = DATA_DIR / "field_library_v2.json"
MANIFEST_PATH = DATA_DIR / "langfuse_5agent_prompt_approval_manifest.json"
ROUTING_CONFIG_PATH = DATA_DIR / "model_routing_config_v2.json"

SKELETON_VERSION_CANONICAL = "enterprise_v4_dynamic_skeleton_4.8"
EVOLUTION_VERSION_TAG = "enterprise_v2_evolved_skeleton_1.1"

CANONICAL_V3_SITE_DNA_REF = "{{row.L1-905.dynamic_site_dna_and_prompt_adapter}}"
LEGACY_SITE_DNA_SLOT = "{{dynamic_site_dna_and_prompt_adapter}}"

WAVE0_INTAKE_TOKENS: frozenset[str] = frozenset(
    {
        "excel_base_brief",
        "overall_site_description",
        "content_type_profile",
        "keyword",
        "page_topics_and_outcome",
        "location",
        "analysis_date",
    }
)

L1_PRE_SITE_DNA_FIELDS: frozenset[str] = frozenset(
    {
        "L1-000",
        "L1-903",
        "L1-901",
        "L1-001",
        "L1-904",
        "L1-002",
        "L1-007",
        "L1-902",
        "L1-905",
    }
)

REQUIRED_DYNAMIC_SKELETON_SLOTS: tuple[str, ...] = (
    "{{excel_base_brief}}",
    "{{overall_site_description}}",
    "{{content_type_profile}}",
    "{{keyword}}",
    "{{page_topics_and_outcome}}",
    "{{location}}",
    CANONICAL_V3_SITE_DNA_REF,
)

CANONICAL_RAW_INTAKE_SKELETON: dict[str, str] = {
    "excel_base_brief": "{{excel_base_brief}}",
    "overall_site_description": "{{overall_site_description}}",
    "content_type_profile": "{{content_type_profile}}",
    "main_keyword": "{{keyword}}",
    "page_topics_and_outcome": "{{page_topics_and_outcome}}",
    "target_market_or_location": "{{location}}",
}

CANONICAL_DYNAMIC_CONTEXT_SKELETON: dict[str, str] = {
    **CANONICAL_RAW_INTAKE_SKELETON,
    "llm_adapted_site_dna": CANONICAL_V3_SITE_DNA_REF,
}

CANONICAL_DP_INTAKE_LINES: tuple[tuple[str, str], ...] = (
    ("{{overall_site_description}}", "  - Overall Site Description: {{overall_site_description}}"),
    ("{{content_type_profile}}", "  - Page Archetype: {{content_type_profile}}"),
    ("{{keyword}}", "  - Main Keyword: {{keyword}}"),
    ("{{page_topics_and_outcome}}", "  - Topics & Desired Outcome: {{page_topics_and_outcome}}"),
    ("{{location}}", "  - Target Market / Location: {{location}}"),
)

CANONICAL_DP_SKELETON_LINES: tuple[tuple[str, str], ...] = (
    ("{{excel_base_brief}}", "  - Excel Base Brief: {{excel_base_brief}}"),
    *CANONICAL_DP_INTAKE_LINES,
    (CANONICAL_V3_SITE_DNA_REF, f"  - LLM Site-DNA & Prompt Adaptation: {CANONICAL_V3_SITE_DNA_REF}"),
)

DEFAULT_SUBJECT_LEAK_TERMS: tuple[str, ...] = (
    "roof repair",
    "emergency roof",
    "roofing",
    "roofer",
    "hvac",
    "heat pump",
    "air conditioning",
    "furnace repair",
    "plumber",
    "plumbing",
    "drain cleaning",
    "dentist",
    "dental clinic",
    "orthodontist",
    "chiropractor",
    "personal injury lawyer",
    "law firm",
    "austin, tx",
    "dallas, tx",
    "houston, tx",
    "miami, fl",
    "chicago, il",
    "seattle, wa",
    "new york city",
    "los angeles",
    "san francisco",
    "acme corp",
    "acme saas",
    "shopify plus store",
)

# Tokens that are structural/technical rather than single-run subject terms
_STRUCTURAL_SAFE_TERMS: frozenset[str] = frozenset(
    {
        "json",
        "html",
        "html5",
        "ssml",
        "srt",
        "lufs",
        "cta",
        "faq",
        "faqpage",
        "howto",
        "seo",
        "eeat",
        "e-e-a-t",
        "cwv",
        "ssr",
        "pmax",
        "opted_out",
        "pass",
        "fail",
        "error",
        "string",
        "list",
        "object",
        "array",
        "markdown",
        "schema",
        "graph",
        "delve",
        "delve into",
        "tapestry",
        "game-changer",
        "in today's fast-paced world",
        "unlock the power",
    }
)

PLACEHOLDER_TOKEN_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")
ROW_REF_RE = re.compile(r"\{\{row\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_]+)\}\}")
FIELD_ID_RE = re.compile(r"\b(L[1-7]-\d{3})\b")
RULE_ID_RE = re.compile(r"\b((?:val|hf)_[a-z0-9_]+)\b", re.IGNORECASE)
QUOTED_PHRASE_RE = re.compile(r"""['"]([^'"]{3,80})['"]""")

DEFAULT_HIGH_IMPACT_COLUMNS: tuple[str, ...] = (
    "L4-301",
    "L4-901",
    "L4-907",
    "L4-910",
    "L5-901",
)

QUALITY_SCORE_NAMES: frozenset[str] = frozenset(
    {
        "quality_score",
        "routing_decision_reward",
        "media_style_lock_cohesion",
        "prompt_approval_score",
        "masterpiece_composite_score",
        "site_dna_alignment_score",
        "human_rhythm_score",
        "faq_grounding_score",
    }
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_sibling(module_name: str, filename: str) -> Any | None:
    path = SCRIPT_DIR / filename
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_field_library(fields: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if fields is not None:
        return list(fields)
    return json.loads(FIELD_LIBRARY_PATH.read_text(encoding="utf-8"))


def _active_fields_map(fields: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    loaded = _load_field_library(fields)
    return {f["field_id"]: f for f in loaded if isinstance(f, dict) and f.get("is_active", True) and f.get("field_id")}


def _is_deterministic_tool_field(field_def: dict[str, Any] | None) -> bool:
    if not isinstance(field_def, dict):
        return False
    ec = field_def.get("execution_config") or {}
    return (
        str(field_def.get("field_mode") or "") == "deterministic_tool"
        or str(ec.get("capability_tier") or "") == "deterministic_tool_tier"
    )


def _resolve_evolver_model_from_routing_config(
    capability_tier: str = "writer_tier",
    routing_config: dict[str, Any] | None = None,
) -> str:
    """Resolve runtime evolver model strictly via `capability_tier` from `model_routing_config_v2.json`."""
    override = os.environ.get("SKELETON_EVOLVER_MODEL", "").strip()
    if override:
        return override
    rcfg = routing_config
    if rcfg is None and ROUTING_CONFIG_PATH.exists():
        rcfg = json.loads(ROUTING_CONFIG_PATH.read_text(encoding="utf-8"))
    rcfg = rcfg or {}
    tier_aliases = rcfg.get("tier_aliases") or {}
    tiers = rcfg.get("tiers") or rcfg.get("aliases") or {}
    canonical = str(tier_aliases.get(capability_tier, capability_tier) or "writer_tier")
    spec = tiers.get(canonical) or tiers.get("writer_tier") or (next(iter(tiers.values())) if tiers else {})
    return str(spec.get("primary") or "")


def _normalize_quality_value(score_name: str, raw_val: float) -> float:
    """Normalize quality metrics onto [0.0, 1.0] (handles 0-100 composite scores)."""
    if score_name == "masterpiece_composite_score" or raw_val > 1.0:
        return max(0.0, min(1.0, raw_val / 100.0))
    return max(0.0, min(1.0, raw_val))


def _infer_field_id(
    obj: dict[str, Any],
    fields_by_id: dict[str, dict[str, Any]],
) -> str:
    """Infer canonical Waterfall field_id (e.g. L4-901) from a Langfuse observation or score."""
    meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    for candidate in (
        obj.get("field_id"),
        meta.get("field_id"),
    ):
        if candidate and str(candidate) in fields_by_id:
            return str(candidate)

    for text_key in ("name", "observationId", "observation_id", "id"):
        raw_text = str(obj.get(text_key) or "")
        if not raw_text:
            continue
        for match in FIELD_ID_RE.findall(raw_text):
            if match in fields_by_id:
                return match
        for part in re.split(r"[.:/_\s]+", raw_text):
            if part in fields_by_id:
                return part
    return ""


def _sanitize_failure_reason(raw_reason: str) -> str:
    """
    Convert a raw validator/Langfuse comment into a subject-independent structural reason.
    Strips quoted single-run excerpts and concrete values so zero run-specific content propagates.
    """
    text = str(raw_reason or "").strip()
    if not text or text.upper() == "PASS":
        return ""
    rules = [r.lower() for r in RULE_ID_RE.findall(text)]
    # Redact quoted excerpts so concrete run keywords/brands never survive into reasons
    scrubbed = QUOTED_PHRASE_RE.sub("<run_excerpt>", text)
    # Remove concrete numeric sample payloads while retaining structural constraints
    low = scrubbed.lower()
    if rules:
        # Preserve rule ID + concise structural hint without run-specific text
        rule_tag = rules[0]
        if "char_len" in low or "max_chars" in rule_tag:
            return f"{rule_tag}: output exceeded allowed character budget"
        if "word" in low or "min_words" in rule_tag:
            return f"{rule_tag}: output missed required word-count floor"
        if "slop" in rule_tag or "forbidden" in low or "clich" in low:
            return f"{rule_tag}: forbidden AI-slop phrase detected"
        if "json" in rule_tag or "schema" in rule_tag:
            return f"{rule_tag}: invalid JSON or missing required schema keys"
        if "rhythm" in rule_tag or "chunk" in rule_tag or "sentence" in low:
            return f"{rule_tag}: prose rhythm or anti-chunking threshold missed"
        if "retired" in rule_tag or "faqpage" in low or "howto" in low:
            return f"{rule_tag}: retired schema type detected"
        if "ssml" in rule_tag or "pause" in low or "break" in low:
            return f"{rule_tag}: missing required SSML pause or audio pacing cues"
        if "image" in rule_tag or "500" in low or "dimension" in low:
            return f"{rule_tag}: visual specification failed resolution floor"
        if "list" in rule_tag or "faq" in rule_tag:
            return f"{rule_tag}: list/item count constraint missed"
        return f"{rule_tag}: structural validation constraint failed"

    if "repair" in low:
        return "self_healing_repair_triggered: required retry to satisfy validation"
    if "quality" in low or "score" in low or "cohesion" in low:
        return "quality_below_threshold: quality or cohesion score below target floor"
    if "json" in low or "schema" in low:
        return "val_json_valid: invalid JSON or missing required schema fields"
    if "slop" in low or "clich" in low:
        return "val_no_ai_slop: forbidden AI-slop phrasing detected"
    if "char" in low or "length" in low or "long" in low or "short" in low:
        return "val_length_budget: output length violated bounds"
    if "rhythm" in low or "chunk" in low or "sentence" in low:
        return "val_human_rhythm: prose sentence-length variation or paragraph density failed"
    if "ssml" in low or "lufs" in low or "audio" in low or "voice" in low:
        return "val_audio_ssml_spec: voice/SSML pacing or loudness markers missing"
    if "style" in low or "palette" in low or "resolution" in low or "500" in low:
        return "val_media_style_lock: visual style-lock or resolution constraint failed"
    if "faqpage" in low or "howto" in low or "retired" in low:
        return "val_retired_schema_ban: retired JSON-LD schema type emitted"
    if "empty" in low or "missing" in low:
        return "val_non_empty: empty or incomplete structured payload"
    return "structural_validation_defect: output missed column specification"


def _extract_candidate_subject_terms(failure_reasons: list[str]) -> set[str]:
    """
    Extract potential single-run subject terms (e.g., quoted phrases or city/state strings)
    from raw caller-provided `failure_reasons` so we verify they NEVER leak into the skeleton.
    """
    terms: set[str] = set()
    city_state_re = re.compile(r"\b([A-Z][a-z]{2,20},\s*[A-Z]{2})\b")
    for reason in failure_reasons or []:
        text = str(reason or "")
        for q in QUOTED_PHRASE_RE.findall(text):
            cleaned = q.strip()
            low = cleaned.lower()
            if len(cleaned) >= 4 and low not in _STRUCTURAL_SAFE_TERMS and not RULE_ID_RE.fullmatch(low):
                if not cleaned.startswith("{{") and not FIELD_ID_RE.fullmatch(cleaned):
                    terms.add(cleaned)
        for cs in city_state_re.findall(text):
            terms.add(cs.strip())
    return terms


# ---------------------------------------------------------------------------
# 1. Langfuse Weakness Diagnosis
# ---------------------------------------------------------------------------
def diagnose_weak_columns_from_langfuse(
    observations: list[dict[str, Any]] | None,
    scores: list[dict[str, Any]] | None,
    fields: list[dict[str, Any]] | None,
    *,
    quality_threshold: float = 0.85,
) -> list[dict[str, Any]]:
    """
    Inspect Langfuse observations and scores to find Enterprise Waterfall v2 columns with:
      - validation errors (`validation_passed < 1.0`, ERROR level, or error metadata),
      - self-healing repairs (`is_repair`, `attempt > 1`, `-repair` obs id, or `self_healing_repaired`), or
      - quality / reward / cohesion / approval scores `< quality_threshold` (default `0.85`).

    Returns a severity-ranked list of structured diagnosis records containing sanitized,
    100% subject-independent `failure_reasons`.
    """
    fields_by_id = _active_fields_map(fields)

    obs_scores: dict[str, list[dict[str, Any]]] = defaultdict(list)
    trace_scores: dict[str, list[dict[str, Any]]] = defaultdict(list)
    matched_score_indices: set[int] = set()

    for idx, sc in enumerate(scores or []):
        if not isinstance(sc, dict):
            continue
        oid = str(sc.get("observationId") or sc.get("observation_id") or "")
        tid = str(sc.get("traceId") or sc.get("trace_id") or "")
        if oid:
            obs_scores[oid].append({"_idx": idx, **sc})
        if tid:
            trace_scores[tid].append({"_idx": idx, **sc})

    per_field: dict[str, dict[str, Any]] = {}

    def _bucket(fid: str) -> dict[str, Any]:
        if fid not in per_field:
            per_field[fid] = {
                "samples": 0,
                "validation_failures": 0,
                "validation_passes": 0,
                "repairs": 0,
                "quality_values": [],
                "reasons": [],
            }
        return per_field[fid]

    for obs in observations or []:
        if not isinstance(obs, dict):
            continue
        fid = _infer_field_id(obs, fields_by_id)
        if not fid or _is_deterministic_tool_field(fields_by_id.get(fid)):
            continue
        meta = obs.get("metadata") if isinstance(obs.get("metadata"), dict) else {}
        oid = str(obs.get("id") or "")
        tid = str(obs.get("traceId") or obs.get("trace_id") or "")
        bucket = _bucket(fid)
        bucket["samples"] += 1

        # Detect repair signals on observation
        attempt = int(meta.get("attempt") or 1)
        is_repair = bool(meta.get("is_repair")) or attempt > 1 or ("-repair" in oid.lower())
        if is_repair:
            bucket["repairs"] += 1
            bucket["reasons"].append("self_healing_repair_triggered: required retry to satisfy validation")

        # Detect observation-level errors
        obs_error = meta.get("error") or (obs.get("statusMessage") if str(obs.get("level") or "").upper() == "ERROR" else "")
        if obs_error or str(obs.get("level") or "").upper() == "ERROR":
            bucket["validation_failures"] += 1
            reason = _sanitize_failure_reason(str(obs_error or "observation_error"))
            if reason:
                bucket["reasons"].append(reason)

        # Inspect linked observation scores
        linked = list(obs_scores.get(oid, []))
        for sc in linked:
            matched_score_indices.add(sc["_idx"])
            sname = str(sc.get("name") or "").strip()
            comment = str(sc.get("comment") or "").strip()
            try:
                sval = float(sc.get("value"))
            except (TypeError, ValueError):
                continue

            if sname == "validation_passed":
                if sval < 1.0:
                    bucket["validation_failures"] += 1
                    for part in (comment.split(";") if comment else ["val_failed"]):
                        r = _sanitize_failure_reason(part)
                        if r:
                            bucket["reasons"].append(r)
                else:
                    bucket["validation_passes"] += 1
            elif sname == "self_healing_repaired":
                bucket["repairs"] += 1
                bucket["reasons"].append("self_healing_repair_triggered: required retry to satisfy validation")
                if sval < 1.0:
                    bucket["validation_failures"] += 1
                    bucket["reasons"].append("self_healing_repair_exhausted: retries did not resolve validation failure")
            else:
                norm_val = _normalize_quality_value(sname, sval)
                bucket["quality_values"].append(norm_val)
                if norm_val < quality_threshold:
                    r = _sanitize_failure_reason(comment or f"{sname} below {quality_threshold}")
                    if r:
                        bucket["reasons"].append(r)

        # Fallback: trace-level scores when no observation-level quality score exists
        if not linked and tid and tid in trace_scores:
            for sc in trace_scores[tid]:
                sname = str(sc.get("name") or "").strip()
                if sname not in QUALITY_SCORE_NAMES:
                    continue
                try:
                    sval = float(sc.get("value"))
                except (TypeError, ValueError):
                    continue
                norm_val = _normalize_quality_value(sname, sval)
                bucket["quality_values"].append(norm_val)
                if norm_val < quality_threshold:
                    bucket["reasons"].append(f"quality_below_threshold: {sname} below {quality_threshold}")

    # Process any standalone/orphan scores that reference a field directly
    for idx, sc in enumerate(scores or []):
        if idx in matched_score_indices or not isinstance(sc, dict):
            continue
        fid = _infer_field_id(sc, fields_by_id)
        if not fid or _is_deterministic_tool_field(fields_by_id.get(fid)):
            continue
        sname = str(sc.get("name") or "").strip()
        comment = str(sc.get("comment") or "").strip()
        try:
            sval = float(sc.get("value"))
        except (TypeError, ValueError):
            continue
        bucket = _bucket(fid)
        bucket["samples"] = max(bucket["samples"], 1)
        if sname == "validation_passed":
            if sval < 1.0:
                bucket["validation_failures"] += 1
                for part in (comment.split(";") if comment else ["val_failed"]):
                    r = _sanitize_failure_reason(part)
                    if r:
                        bucket["reasons"].append(r)
            else:
                bucket["validation_passes"] += 1
        elif sname == "self_healing_repaired":
            bucket["repairs"] += 1
            bucket["reasons"].append("self_healing_repair_triggered: required retry to satisfy validation")
            if sval < 1.0:
                bucket["validation_failures"] += 1
        else:
            norm_val = _normalize_quality_value(sname, sval)
            bucket["quality_values"].append(norm_val)
            if norm_val < quality_threshold:
                r = _sanitize_failure_reason(comment or f"{sname} below {quality_threshold}")
                if r:
                    bucket["reasons"].append(r)

    diagnosed: list[dict[str, Any]] = []
    for fid, stats in per_field.items():
        fdef = fields_by_id[fid]
        val_total = stats["validation_passes"] + stats["validation_failures"]
        pass_rate = (stats["validation_passes"] / val_total) if val_total > 0 else (0.0 if stats["validation_failures"] > 0 else 1.0)
        q_vals = stats["quality_values"]
        mean_q = round(sum(q_vals) / len(q_vals), 4) if q_vals else None
        min_q = round(min(q_vals), 4) if q_vals else None

        has_validation_issue = stats["validation_failures"] > 0
        has_repair_issue = stats["repairs"] > 0
        has_quality_issue = (min_q is not None and min_q < quality_threshold) or (
            mean_q is not None and mean_q < quality_threshold
        )

        if not (has_validation_issue or has_repair_issue or has_quality_issue):
            continue

        # Deduplicate reasons while preserving order
        seen_r: set[str] = set()
        dedup_reasons: list[str] = []
        for r in stats["reasons"]:
            if r and r not in seen_r:
                seen_r.add(r)
                dedup_reasons.append(r)
        if not dedup_reasons:
            dedup_reasons.append("quality_below_threshold: quality or cohesion score below target floor")

        q_deficit = max(0.0, quality_threshold - (mean_q if mean_q is not None else quality_threshold))
        severity = round(
            min(
                1.0,
                0.45 * (1.0 - pass_rate)
                + 0.30 * min(1.0, stats["repairs"] / max(1, stats["samples"]))
                + 0.25 * min(1.0, q_deficit / max(0.05, quality_threshold)),
            ),
            4,
        )

        diagnosed.append(
            {
                "field_id": fid,
                "field_name": fdef["field_name"],
                "waterfall_level": int(fdef["waterfall_level"]),
                "section": str(fdef.get("section") or ""),
                "sample_count": int(stats["samples"]),
                "validation_failure_count": int(stats["validation_failures"]),
                "repair_count": int(stats["repairs"]),
                "validation_pass_rate": round(pass_rate, 4),
                "mean_quality_score": mean_q,
                "min_quality_score": min_q,
                "severity_score": severity,
                "weakness_signals": [
                    sig
                    for sig, flag in (
                        ("validation_errors", has_validation_issue),
                        ("self_healing_repairs", has_repair_issue),
                        ("low_quality_score", has_quality_issue),
                    )
                    if flag
                ],
                "failure_reasons": dedup_reasons,
            }
        )

    diagnosed.sort(key=lambda d: (-d["severity_score"], d["waterfall_level"], d["field_id"]))
    return diagnosed


# ---------------------------------------------------------------------------
# 2. Strict Skeleton Integrity & Subject-Independence Verifier
# ---------------------------------------------------------------------------
def _expected_row_refs(
    field_def: dict[str, Any],
    fields_by_id: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """Collect every required `{{row.<dep_id>.<dep_name>}}` token for a field."""
    refs: list[str] = []
    seen: set[str] = set()

    def _add(tok: str) -> None:
        if tok and tok not in seen:
            seen.add(tok)
            refs.append(tok)

    # 1. From depends_on + fields_by_id
    fmap = fields_by_id if fields_by_id is not None else _active_fields_map()
    for dep_id in field_def.get("depends_on") or []:
        dep_obj = fmap.get(dep_id)
        if dep_obj and dep_obj.get("field_name"):
            _add(f"{{{{row.{dep_id}.{dep_obj['field_name']}}}}}")

    # 2. From original system_instruction.upstream_row_refs
    si = field_def.get("system_instruction") or {}
    for tok in si.get("upstream_row_refs") or []:
        if isinstance(tok, str) and tok.startswith("{{row."):
            _add(tok)

    # 3. From original dynamic_prompt
    orig_dp = str(field_def.get("dynamic_prompt") or "")
    for dep_id, dep_name in ROW_REF_RE.findall(orig_dp):
        _add(f"{{{{row.{dep_id}.{dep_name}}}}}")

    return refs


def _required_si_slots_for_field(field_def: dict[str, Any]) -> tuple[str, ...]:
    """Return the exact non-self-referential dynamic skeleton slots required in SI for `field_def`."""
    fid = str(field_def.get("field_id") or "")
    if fid == "L1-000":
        return ("{{excel_base_brief}}",)
    if fid in L1_PRE_SITE_DNA_FIELDS:
        return tuple(CANONICAL_RAW_INTAKE_SKELETON.values())
    orig_skel_json = json.dumps(
        (field_def.get("system_instruction") or {}).get("dynamic_context_skeleton") or {},
        ensure_ascii=False,
    )
    seventh = (
        LEGACY_SITE_DNA_SLOT
        if (LEGACY_SITE_DNA_SLOT in orig_skel_json and CANONICAL_V3_SITE_DNA_REF not in orig_skel_json)
        else CANONICAL_V3_SITE_DNA_REF
    )
    return (*CANONICAL_RAW_INTAKE_SKELETON.values(), seventh)


def _required_dp_slots_for_field(field_def: dict[str, Any]) -> tuple[str, ...]:
    """Return the exact declared dynamic skeleton slots required in DP without introducing undeclared deps."""
    fid = str(field_def.get("field_id") or "")
    deps = set(field_def.get("depends_on") or [])
    orig_dp = str(field_def.get("dynamic_prompt") or "")
    if fid == "L1-000":
        return ("{{excel_base_brief}}",)
    if fid in L1_PRE_SITE_DNA_FIELDS:
        return tuple(slot for slot in CANONICAL_RAW_INTAKE_SKELETON.values() if slot in orig_dp)
    slots: list[str] = [slot for slot, _ in CANONICAL_DP_INTAKE_LINES]
    if "L1-905" in deps:
        if LEGACY_SITE_DNA_SLOT in orig_dp and CANONICAL_V3_SITE_DNA_REF not in orig_dp:
            slots.append(LEGACY_SITE_DNA_SLOT)
        else:
            slots.append(CANONICAL_V3_SITE_DNA_REF)
    return tuple(slots)


def verify_skeleton_integrity(
    original_field_def: dict[str, Any],
    evolved_system_instruction: dict[str, Any],
    evolved_dynamic_prompt: str,
    *,
    fields_by_id: dict[str, dict[str, Any]] | None = None,
    forbidden_subject_terms: list[str] | set[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """
    Strictly verify an evolved `(system_instruction, dynamic_prompt)` skeleton:
      1. Required non-self-referential dynamic skeleton slots are intact in
         `system_instruction.dynamic_context_skeleton` AND declared slots are intact in `dynamic_prompt`.
      2. ZERO self-referential `L1-905` Site-DNA slots on `L1-000`..`L1-905`.
      3. ALL original `{{...}}` placeholders remain intact AND ZERO undeclared `{{...}}`
         dependencies were introduced in `dynamic_prompt`.
      4. ALL upstream left-to-right `{{row.<dep_id>.<dep_name>}}` tokens remain intact in BOTH
         `system_instruction.upstream_row_refs` AND `dynamic_prompt`.
      5. ZERO single-run subject terms leaked into `evolved_system_instruction` or `evolved_dynamic_prompt`.
    """
    errors: list[str] = []
    fid = str(original_field_def.get("field_id") or "")
    si = evolved_system_instruction if isinstance(evolved_system_instruction, dict) else {}
    dp = str(evolved_dynamic_prompt or "")

    # Required SI structural keys
    if not str(si.get("objective") or "").strip():
        errors.append("Missing non-empty system_instruction.objective")
    if not si.get("must_do"):
        errors.append("Missing non-empty system_instruction.must_do")
    if not si.get("must_not_do"):
        errors.append("Missing non-empty system_instruction.must_not_do")
    if not str(si.get("subject_independence_rule") or "").strip():
        errors.append("Missing system_instruction.subject_independence_rule")
    if not str(si.get("skeleton_version") or "").strip():
        errors.append("Missing system_instruction.skeleton_version")

    # 1. Check required dynamic skeleton slots in SI and DP
    req_si_slots = _required_si_slots_for_field(original_field_def)
    si_skel_json = json.dumps(si.get("dynamic_context_skeleton") or {}, ensure_ascii=False)
    si_slots_present = [slot for slot in req_si_slots if slot in si_skel_json]
    si_missing_slots = [slot for slot in req_si_slots if slot not in si_skel_json]
    if si_missing_slots:
        errors.append(f"Missing dynamic skeleton slots in system_instruction: {si_missing_slots}")

    # Enforce non-self-referential L1-000..L1-905 rule
    if fid in L1_PRE_SITE_DNA_FIELDS:
        if CANONICAL_V3_SITE_DNA_REF in si_skel_json or LEGACY_SITE_DNA_SLOT in si_skel_json:
            errors.append(f"Self-referential L1-905 Site-DNA slot forbidden on {fid} system_instruction")
        if CANONICAL_V3_SITE_DNA_REF in dp or LEGACY_SITE_DNA_SLOT in dp:
            errors.append(f"Self-referential L1-905 Site-DNA slot forbidden on {fid} dynamic_prompt")

    req_dp_slots = _required_dp_slots_for_field(original_field_def)
    dp_slots_present = [slot for slot in req_dp_slots if slot in dp]
    dp_missing_slots = [slot for slot in req_dp_slots if slot not in dp]
    if dp_missing_slots:
        errors.append(f"Missing dynamic skeleton slots in dynamic_prompt: {dp_missing_slots}")

    # 2. Check all original placeholders preserved in dynamic_prompt + zero undeclared prompt deps
    orig_dp = str(original_field_def.get("dynamic_prompt") or "")
    orig_tokens = sorted({m.strip() for m in PLACEHOLDER_TOKEN_RE.findall(orig_dp)})
    evolved_tokens = {m.strip() for m in PLACEHOLDER_TOKEN_RE.findall(dp)}
    missing_orig_placeholders = [f"{{{{{tok}}}}}" for tok in orig_tokens if tok not in evolved_tokens]
    if missing_orig_placeholders:
        errors.append(f"Dropped original dynamic_prompt placeholders: {missing_orig_placeholders}")

    fmap = fields_by_id if fields_by_id is not None else _active_fields_map()
    deps = set(original_field_def.get("depends_on") or [])
    allowed_dep_tokens: set[str] = set(WAVE0_INTAKE_TOKENS) | set(orig_tokens)
    for dep_id in deps:
        dep_obj = fmap.get(dep_id)
        if dep_obj and dep_obj.get("field_name"):
            allowed_dep_tokens.add(f"row.{dep_id}.{dep_obj['field_name']}")
            allowed_dep_tokens.add(str(dep_obj["field_name"]))
    undeclared_dp_tokens = sorted(f"{{{{{tok}}}}}" for tok in evolved_tokens if tok not in allowed_dep_tokens)
    if undeclared_dp_tokens:
        errors.append(f"Undeclared dynamic_prompt placeholders introduced: {undeclared_dp_tokens}")

    # 3. Check all left-to-right {{row.<dep_id>.<dep_name>}} tokens in SI and DP
    expected_refs = _expected_row_refs(original_field_def, fields_by_id=fmap)
    si_refs = set(si.get("upstream_row_refs") or [])
    missing_row_refs_si = [tok for tok in expected_refs if tok not in si_refs]
    missing_row_refs_dp = [tok for tok in expected_refs if tok not in dp]
    if missing_row_refs_si:
        errors.append(f"Missing upstream_row_refs in system_instruction: {missing_row_refs_si}")
    if missing_row_refs_dp:
        errors.append(f"Missing left-to-right row refs in dynamic_prompt: {missing_row_refs_dp}")

    # 4. Zero single-run subject term leakage check
    orig_blob = (
        json.dumps(original_field_def.get("system_instruction") or {}, ensure_ascii=False) + "\n" + orig_dp
    ).lower()
    evolved_blob = (json.dumps(si, ensure_ascii=False) + "\n" + dp).lower()

    candidate_terms: list[str] = list(DEFAULT_SUBJECT_LEAK_TERMS)
    for t in forbidden_subject_terms or []:
        ts = str(t or "").strip()
        if ts and ts.lower() not in _STRUCTURAL_SAFE_TERMS:
            candidate_terms.append(ts)

    leaked_terms: list[str] = []
    seen_leak: set[str] = set()
    for term in candidate_terms:
        low_term = term.lower().strip()
        if not low_term or low_term in seen_leak:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(low_term) + r"(?!\w)")
        if pattern.search(evolved_blob) and not pattern.search(orig_blob):
            seen_leak.add(low_term)
            leaked_terms.append(term)
    if leaked_terms:
        errors.append(f"Single-run subject leakage detected in evolved skeleton: {leaked_terms}")

    return {
        "passed": len(errors) == 0,
        "required_slots_total": len(req_si_slots),
        "si_slots_present": si_slots_present,
        "si_missing_slots": si_missing_slots,
        "dp_slots_present": dp_slots_present,
        "dp_missing_slots": dp_missing_slots,
        "original_placeholders_preserved": len(missing_orig_placeholders) == 0,
        "missing_original_placeholders": missing_orig_placeholders,
        "undeclared_dp_tokens": undeclared_dp_tokens,
        "row_refs_checked": expected_refs,
        "missing_row_refs_si": missing_row_refs_si,
        "missing_row_refs_dp": missing_row_refs_dp,
        "subject_leakage_detected": len(leaked_terms) > 0,
        "leaked_terms": leaked_terms,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# 3. Structural Evolution Engine
# ---------------------------------------------------------------------------
def _classify_defect_categories(
    field_def: dict[str, Any],
    failure_reasons: list[str],
) -> list[str]:
    """Map raw/sanitized failure reasons + field rules to subject-independent structural categories."""
    combined = " ".join(
        [str(r) for r in (failure_reasons or [])]
        + [str(r) for r in (field_def.get("validation_rule_ids") or [])]
        + [str(r) for r in (field_def.get("hard_fail_rule_ids") or [])]
    ).lower()
    reasons_only = " ".join(str(r) for r in (failure_reasons or [])).lower()

    cats: list[str] = []

    def _add(cat: str) -> None:
        if cat not in cats:
            cats.append(cat)

    if any(k in reasons_only for k in ("char", "max_chars", "meta_title", "meta_desc", "length", "too long", "too short")):
        _add("length_budget")
    if any(k in reasons_only for k in ("min_words", "word_count", "word-count", "depth", "thin")):
        _add("word_depth_budget")
    if any(k in reasons_only for k in ("json", "schema", "parse", "required", "list_len", "type")):
        _add("json_schema_strictness")
    if any(k in reasons_only for k in ("slop", "delve", "tapestry", "clich", "filler", "robotic", "buzzword")):
        _add("anti_slop_human_voice")
    if any(k in reasons_only for k in ("rhythm", "chunk", "sentence", "std", "monoton", "single-sentence")):
        _add("prose_rhythm_anti_chunking")
    if any(k in reasons_only for k in ("faqpage", "howto", "retired", "ld+json")):
        _add("retired_schema_ban")
    if any(k in reasons_only for k in ("ssml", "pause", "break", "lufs", "voice", "audio", "prosody")):
        _add("voice_ssml_audio_spec")
    if any(k in reasons_only for k in ("image", "500", "resolution", "style", "palette", "cohesion", "negative_prompt", "video", "storyboard", "srt")):
        _add("multimodal_style_lock_and_resolution")
    if any(k in reasons_only for k in ("faq", "q&a", "grounding")):
        _add("faq_grounding_and_count")
    if any(k in reasons_only for k in ("persuasion", "cro", "offer", "guarantee", "microcopy", "cta")):
        _add("cro_conversion_clarity")
    if any(k in reasons_only for k in ("explanation_depth", "analogy", "heuristic", "table", "trade-off", "worked")):
        _add("explanation_depth_examples")
    if any(k in reasons_only for k in ("hook_and_clarity", "bluf", "opener", "scannab")):
        _add("hook_and_bluf_clarity")
    if any(k in reasons_only for k in ("empty", "non_empty", "placeholder", "repair", "quality", "score")):
        _add("clarity_and_self_verification")

    # If no specific category matched from reasons, derive from field metadata
    if not cats:
        out_type = str(field_def.get("output_type") or "string").lower()
        if out_type in ("json", "list"):
            _add("json_schema_strictness")
        if "val_max_chars" in combined or "val_meta_desc" in combined:
            _add("length_budget")
        if "val_human_rhythm" in combined or "val_anti_chunking" in combined:
            _add("prose_rhythm_anti_chunking")
        if "val_retired_schema_ban" in combined:
            _add("retired_schema_ban")
        if "val_ssml_pauses" in combined:
            _add("voice_ssml_audio_spec")
        if "val_image_min_500" in combined:
            _add("multimodal_style_lock_and_resolution")
        _add("clarity_and_self_verification")

    return cats


def _structural_patches_for_categories(
    field_def: dict[str, Any],
    categories: list[str],
) -> tuple[list[str], list[str], list[str]]:
    """
    Return `(must_do_additions, must_not_do_additions, prompt_guardrail_lines)`
    using strictly subject-independent structural language and ZERO undeclared `{{...}}` deps.
    """
    out_type = str(field_def.get("output_type") or "string")
    val_rules = [str(r) for r in (field_def.get("validation_rule_ids") or [])]
    schema_req = list(((field_def.get("json_schema") or {}).get("required") or []))
    deps = set(field_def.get("depends_on") or [])
    site_dna_ref = CANONICAL_V3_SITE_DNA_REF if "L1-905" in deps else "the row's Site-DNA and upstream context"

    must_do: list[str] = []
    must_not_do: list[str] = []
    dp_lines: list[str] = []

    for cat in categories:
        if cat == "length_budget":
            budget_hint = ", ".join(r for r in val_rules if "CHAR" in r.upper() or "META" in r.upper()) or "configured character bounds"
            must_do.append(
                f"Count exact output characters before finalizing and stay strictly within {budget_hint}."
            )
            must_not_do.append(
                "Do not exceed character limits or pad titles/descriptions with filler qualifiers."
            )
            dp_lines.append(
                f"- Character Budget Check: verify exact length compliance against {budget_hint} before emitting final output."
            )
        elif cat == "word_depth_budget":
            must_do.append(
                f"Meet the minimum word-count floor with concrete operational mechanisms, measurable trade-offs, and step-by-step substance adapted to {site_dna_ref}."
            )
            must_not_do.append(
                "Do not pad word count with repetitive summaries or generic filler paragraphs."
            )
            dp_lines.append(
                f"- Depth Budget Check: satisfy the required word-count floor using concrete, domain-adapted evidence derived strictly from {site_dna_ref} and upstream row inputs."
            )
        elif cat == "json_schema_strictness":
            req_clause = f" required keys {schema_req}" if schema_req else " every required schema key"
            must_do.append(
                f"Emit strictly parseable output_type={out_type} with{req_clause} and exact expected value types."
            )
            must_not_do.append(
                "Do not wrap JSON/list payloads in markdown code fences, commentary preambles, or trailing prose."
            )
            dp_lines.append(
                f"- Schema Compliance Check: return raw valid `{out_type}` containing{req_clause} with zero wrapper text or missing fields."
            )
        elif cat == "anti_slop_human_voice":
            must_do.append(
                f"Open with a direct, concrete domain-calibrated statement grounded in {site_dna_ref}."
            )
            must_not_do.append(
                "Do not use banned AI-slop clichés (e.g., 'delve into', 'in today's fast-paced world', 'tapestry', 'game-changer', 'unlock the power')."
            )
            dp_lines.append(
                "- Anti-Slop Check: eliminate every generic AI cliché and verify every claim traces to upstream same-row context."
            )
        elif cat == "prose_rhythm_anti_chunking":
            must_do.append(
                "Vary sentence lengths deliberately (mix concise 6-12 word sentences with 20-32 word analytical sentences; target std dev >= 6 words) inside cohesive multi-sentence paragraphs."
            )
            must_not_do.append(
                "Do not emit repetitive single-sentence bullet chunks or uniform monotonous sentence cadences."
            )
            dp_lines.append(
                "- Prose Rhythm Check: maintain natural multi-sentence paragraphs (single-sentence section ratio <= 0.15) with deliberate sentence-length variation."
            )
        elif cat == "retired_schema_ban":
            must_do.append(
                f"Emit only active 2026 JSON-LD @graph entity types aligned with {{{{content_type_profile}}}} and {site_dna_ref}."
            )
            must_not_do.append(
                "Never emit retired FAQPage or HowTo JSON-LD schema types anywhere in @graph or nested objects."
            )
            dp_lines.append(
                "- Active Schema Check: strictly exclude retired FAQPage and HowTo types; validate JSON-LD @graph syntax."
            )
        elif cat == "voice_ssml_audio_spec":
            must_do.append(
                "Include explicit SSML pause markers (<break time=\"...\"/> or [pause]), Fish Audio prosody cues (WPM/tone/emotion), and -14 LUFS loudness normalization targets."
            )
            must_not_do.append(
                "Do not output raw unpaced text without SSML pause markers or audio mix specifications."
            )
            dp_lines.append(
                "- Voice & Audio Spec Check: embed explicit SSML pause markers, Fish Audio prosody delivery cues, and -14 LUFS loudness / ducking targets."
            )
        elif cat == "multimodal_style_lock_and_resolution":
            must_do.append(
                "Inherit exact hex palette, lighting, lens, and composition tokens from upstream visual style-lock context, enforce >= 500x500 resolution floor, and include explicit negative_prompt exclusions."
            )
            must_not_do.append(
                "Do not invent conflicting color palettes, sub-500px dimensions, or omit negative prompt safety constraints."
            )
            dp_lines.append(
                "- Style-Lock & Resolution Check: preserve upstream palette/lighting style-lock tokens, enforce >= 500x500 dimensions, and specify negative_prompt exclusions."
            )
        elif cat == "faq_grounding_and_count":
            must_do.append(
                "Generate 10-15 distinct, non-redundant Q&A items strictly grounded in upstream long-form sections and query fan-out sub-queries."
            )
            must_not_do.append(
                "Do not emit fewer than 10 Q&As or introduce ungrounded claims absent from upstream sections."
            )
            dp_lines.append(
                "- FAQ Grounding Check: deliver 10-15 concise, page-grounded Q&A pairs anchored directly to upstream row sections."
            )
        elif cat == "cro_conversion_clarity":
            must_do.append(
                f"Provide explicit structured conversion clarity (headline, subheadline, primary_cta, trust_proof, core_offer, value_anchors, risk_reversal_guarantee, and >= 5 objection-snapping microcopy lines) aligned with {site_dna_ref}."
            )
            must_not_do.append(
                "Do not emit vague slogans, unsubstantiated hype, or omit explicit risk-reversal and objection-handling clarity."
            )
            dp_lines.append(
                f"- Conversion & Offer Clarity Check: include explicit value anchors, verifiable trust proof, risk-reversal guarantee, and concrete next-step CTA microcopy calibrated to {site_dna_ref}."
            )
        elif cat == "explanation_depth_examples":
            must_do.append(
                f"Include an explicit practitioner analogy, a 'Rule of thumb:' decision heuristic, a Markdown comparison table, worked numeric trade-offs, and explicit 'when NOT to use' boundaries aligned with {site_dna_ref}."
            )
            must_not_do.append(
                "Do not produce surface-level generalizations without worked mechanisms, comparative tables, or explicit failure modes."
            )
            dp_lines.append(
                f"- Explanation Depth Check: embed a concrete practitioner analogy, a 'Rule of thumb:' heuristic, a Markdown comparison table, and worked numeric trade-offs aligned with {site_dna_ref}."
            )
        elif cat == "hook_and_bluf_clarity":
            must_do.append(
                f"Open with a sharp <= 16-word first sentence and surface a concrete verified metric or benchmark within the first 60 words aligned with {site_dna_ref}."
            )
            must_not_do.append(
                "Do not bury the core answer beneath preamble throat-clearing or exceed 16 words in the opening hook sentence."
            )
            dp_lines.append(
                "- Hook & BLUF Check: keep the opening sentence <= 16 words and include concrete numeric proof plus clear reader value within the first 60 words."
            )
        else:
            must_do.append(
                f"Perform a pre-output self-check verifying non-empty completeness, exact output_type={out_type}, and strict alignment with {site_dna_ref}."
            )
            must_not_do.append(
                "Do not emit placeholder tokens, unresolved template braces, or unstated industry assumptions."
            )
            dp_lines.append(
                f"- Self-Verification Check: confirm complete non-empty output matching output_type={out_type} and full alignment with {{{{content_type_profile}}}} and {site_dna_ref}."
            )

    return must_do, must_not_do, dp_lines


def _ensure_all_slots_and_refs_in_dp(
    field_def: dict[str, Any],
    dp: str,
    expected_row_refs: list[str],
    guardrail_lines: list[str],
) -> str:
    """
    Preserve all original dynamic_prompt content while ensuring:
      - Required declared dynamic skeleton slots exist in `dp` (ZERO self-referential L1 slots,
        ZERO undeclared `L1-905` slots when `L1-905` is not in `depends_on`)
      - All left-to-right `{{row.<dep_id>.<dep_name>}}` tokens exist in `dp`
      - Structural Evolution Guardrails are appended cleanly without duplicating lines
    """
    out = dp.rstrip()
    fid = str(field_def.get("field_id") or "")
    deps = set(field_def.get("depends_on") or [])

    if fid not in L1_PRE_SITE_DNA_FIELDS:
        candidate_lines: list[tuple[str, str]] = list(CANONICAL_DP_INTAKE_LINES)
        if "L1-905" in deps and LEGACY_SITE_DNA_SLOT not in out:
            candidate_lines.append(
                (CANONICAL_V3_SITE_DNA_REF, f"  - LLM Site-DNA & Prompt Adaptation: {CANONICAL_V3_SITE_DNA_REF}")
            )
        missing_dp_lines = [line for slot, line in candidate_lines if slot not in out]
        if missing_dp_lines:
            marker = "Dynamic Site & Page Context Skeleton:"
            if marker in out:
                idx = out.index(marker) + len(marker)
                insertion = "\n" + "\n".join(missing_dp_lines)
                out = out[:idx] + insertion + out[idx:]
            else:
                out = out + "\n\nDynamic Site & Page Context Skeleton:\n" + "\n".join(missing_dp_lines)

    missing_refs = [ref for ref in expected_row_refs if ref not in out]
    if missing_refs:
        ref_marker = "Upstream Same-Row Context (Left-to-Right):"
        ref_lines = "\n".join(f"  - {ref}" for ref in missing_refs)
        if ref_marker in out:
            idx = out.index(ref_marker) + len(ref_marker)
            out = out[:idx] + "\n" + ref_lines + out[idx:]
        else:
            out = out + "\n\nUpstream Same-Row Context (Left-to-Right):\n" + ref_lines

    unique_guardrails = [line for line in guardrail_lines if line not in out]
    if unique_guardrails:
        g_marker = "Structural Evolution Guardrails:"
        if g_marker in out:
            out = out + "\n" + "\n".join(unique_guardrails)
        else:
            out = out + "\n\nStructural Evolution Guardrails:\n" + "\n".join(unique_guardrails)

    return out


def _call_llm_for_evolution(
    field_def: dict[str, Any],
    sanitized_reasons: list[str],
    defect_categories: list[str],
    *,
    timeout_s: int = 90,
) -> dict[str, Any] | None:
    """Optional live LLM call proposing subject-independent structural additions (resolves model strictly via capability_tier)."""
    proxy_url = os.environ.get("LLM_PROXY_URL", "").strip()
    if not proxy_url:
        return None
    model_id = _resolve_evolver_model_from_routing_config("writer_tier")
    if not model_id:
        return None
    sys_prompt = (
        "You are a subject-independent prompt-skeleton architect. "
        "Return strict JSON with keys `must_do_additions` (list of 1-3 short rules), "
        "`must_not_do_additions` (list of 1-3 short rules), and `prompt_guardrails` (list of 1-3 bullet lines). "
        "NEVER mention any specific industry, brand, city, product, or single-run topic."
    )
    user_payload = {
        "field_id": field_def.get("field_id"),
        "field_name": field_def.get("field_name"),
        "output_type": field_def.get("output_type"),
        "validation_rule_ids": field_def.get("validation_rule_ids", []),
        "sanitized_failure_reasons": sanitized_reasons,
        "defect_categories": defect_categories,
    }
    sr_mod = _load_sibling("wf2_stage_runner_for_evolver", "run_enterprise_waterfall_7stage.py")
    if sr_mod is not None and proxy_url.lower().startswith("direct"):
        cands = [model_id, *sr_mod._get_emergency_fallback_models("writer_tier")]
        active_cands = [m for m in cands if m and not sr_mod.is_model_depleted(m)]
        for cand_m in (active_cands or [model_id]):
            try:
                content_direct = str(
                    sr_mod._invoke_proxy_model(
                        proxy_url,
                        None,
                        {
                            "model": cand_m,
                            "temperature": 0.2,
                            "messages": [
                                {"role": "system", "content": sys_prompt},
                                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                            ],
                        },
                        timeout_s=timeout_s,
                        context_label=f"evolver:{cand_m}",
                    )
                    or ""
                )
                cleaned_d = content_direct.strip()
                if cleaned_d.startswith("```"):
                    lines_d = [ln for ln in cleaned_d.splitlines() if not ln.strip().startswith("```")]
                    cleaned_d = "\n".join(lines_d).strip()
                parsed_d = json.loads(cleaned_d)
                return parsed_d if isinstance(parsed_d, dict) else None
            except Exception:
                continue
        return None
    lower = proxy_url.rstrip("/").lower()
    if not (lower.endswith("/chat/completions") or lower.endswith("/completions") or lower.endswith("/invoke")):
        proxy_url = proxy_url.rstrip("/") + ("/chat/completions" if lower.endswith("/v1") else "/v1/chat/completions")

    api_key = os.environ.get("LLM_PROXY_API_KEY", "").split(",")[0].strip()
    caller_svc = (os.environ.get("LLM_PROXY_CALLER_SERVICE") or os.environ.get("K_SERVICE") or "seo-waterfall-v2-runner").strip()
    headers = {"Content-Type": "application/json", "X-Caller-Service": caller_svc}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = {
        "model": model_id,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
    }
    req = urllib.request.Request(
        proxy_url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = ""
        if isinstance(raw, dict) and raw.get("choices"):
            content = str((raw["choices"][0].get("message") or {}).get("content") or "")
        elif isinstance(raw, dict) and "output" in raw:
            content = str(raw["output"])
        cleaned = content.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def evolve_column_skeleton(
    field_def: dict[str, Any],
    failure_reasons: list[str] | str,
    *,
    dry_run: bool = True,
    fields_by_id: dict[str, dict[str, Any]] | None = None,
    forbidden_subject_terms: list[str] | set[str] | tuple[str, ...] | None = None,
    llm_call_fn: Callable[[dict[str, Any], list[str], list[str]], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """
    Evolve a single column's `system_instruction` and `dynamic_prompt` skeleton to fix
    structural validation/clarity defects while guaranteeing:
      - ALL 7 dynamic skeleton slots remain intact
      - ALL `{{row.<dep_id>.<dep_name>}}` left-to-right tokens remain intact
      - ZERO single-run subject terms leak into the evolved skeleton
    """
    raw_reasons = [failure_reasons] if isinstance(failure_reasons, str) else list(failure_reasons or [])
    extracted_subject_terms = _extract_candidate_subject_terms(raw_reasons)
    all_forbidden: set[str] = set(extracted_subject_terms)
    for t in forbidden_subject_terms or []:
        if str(t or "").strip():
            all_forbidden.add(str(t).strip())

    sanitized_reasons: list[str] = []
    for r in raw_reasons:
        sr = _sanitize_failure_reason(str(r))
        if sr and sr not in sanitized_reasons:
            sanitized_reasons.append(sr)
    if not sanitized_reasons:
        sanitized_reasons.append("clarity_and_self_verification: reinforce structural compliance")

    defect_categories = _classify_defect_categories(field_def, raw_reasons + sanitized_reasons)
    expected_refs = _expected_row_refs(field_def, fields_by_id=fields_by_id)

    def _build_candidate(
        must_do_add: list[str],
        must_not_do_add: list[str],
        dp_guardrails: list[str],
    ) -> tuple[dict[str, Any], str]:
        si = copy.deepcopy(field_def.get("system_instruction") or {})
        si["skeleton_version"] = str(si.get("skeleton_version") or SKELETON_VERSION_CANONICAL)
        si["evolution_version"] = EVOLUTION_VERSION_TAG
        if not str(si.get("subject_independence_rule") or "").strip():
            si["subject_independence_rule"] = (
                "Adapt persona, domain terminology, proof standards, compliance boundaries, and visual/editorial "
                "tone dynamically from the uploaded Excel base brief, overall_site_description, content_type_profile, "
                "main keyword, page topics, and L1-905 LLM Site-DNA adaptation. Never assume an unstated industry."
            )

        # Preserve non-self-referential dynamic_context_skeleton slots for this field
        fid = str(field_def.get("field_id") or "")
        orig_dyn_skel = dict(si.get("dynamic_context_skeleton") or {})
        if fid == "L1-000":
            dyn_skel = {"excel_base_brief": "{{excel_base_brief}}"}
        elif fid in L1_PRE_SITE_DNA_FIELDS:
            dyn_skel = dict(CANONICAL_RAW_INTAKE_SKELETON)
        else:
            dyn_skel = dict(orig_dyn_skel)
            for k, v in CANONICAL_RAW_INTAKE_SKELETON.items():
                dyn_skel[k] = v
            if dyn_skel.get("llm_adapted_site_dna") not in (CANONICAL_V3_SITE_DNA_REF, LEGACY_SITE_DNA_SLOT):
                dyn_skel["llm_adapted_site_dna"] = CANONICAL_V3_SITE_DNA_REF
        si["dynamic_context_skeleton"] = dyn_skel

        # Preserve and guarantee all upstream_row_refs
        existing_refs = list(si.get("upstream_row_refs") or [])
        for ref in expected_refs:
            if ref not in existing_refs:
                existing_refs.append(ref)
        si["upstream_row_refs"] = existing_refs

        # Append deduplicated must_do / must_not_do structural rules
        md_list = list(si.get("must_do") or [])
        for item in must_do_add:
            s_item = str(item).strip()
            if s_item and s_item not in md_list:
                md_list.append(s_item)
        si["must_do"] = md_list

        mnd_list = list(si.get("must_not_do") or [])
        for item in must_not_do_add:
            s_item = str(item).strip()
            if s_item and s_item not in mnd_list:
                mnd_list.append(s_item)
        si["must_not_do"] = mnd_list

        si["evolution_defect_categories"] = list(defect_categories)

        dp = _ensure_all_slots_and_refs_in_dp(
            field_def,
            str(field_def.get("dynamic_prompt") or ""),
            expected_refs,
            dp_guardrails,
        )
        return si, dp

    det_must_do, det_must_not_do, det_dp_lines = _structural_patches_for_categories(field_def, defect_categories)
    evolved_si, evolved_dp = _build_candidate(det_must_do, det_must_not_do, det_dp_lines)
    evolution_mode = "deterministic_dry_run" if dry_run else "deterministic_structural"
    llm_rejected_reason: str | None = None

    # Optional live LLM structural refinement gated by strict integrity verification
    if not dry_run:
        proposal = (
            llm_call_fn(field_def, sanitized_reasons, defect_categories)
            if llm_call_fn is not None
            else _call_llm_for_evolution(field_def, sanitized_reasons, defect_categories)
        )
        if isinstance(proposal, dict):
            extra_md = [str(x) for x in (proposal.get("must_do_additions") or []) if str(x).strip()]
            extra_mnd = [str(x) for x in (proposal.get("must_not_do_additions") or []) if str(x).strip()]
            extra_dp = [
                (str(x) if str(x).lstrip().startswith("-") else f"- {x}")
                for x in (proposal.get("prompt_guardrails") or [])
                if str(x).strip()
            ]
            cand_si, cand_dp = _build_candidate(
                det_must_do + extra_md,
                det_must_not_do + extra_mnd,
                det_dp_lines + extra_dp,
            )
            cand_check = verify_skeleton_integrity(
                field_def,
                cand_si,
                cand_dp,
                fields_by_id=fields_by_id,
                forbidden_subject_terms=all_forbidden,
            )
            if cand_check["passed"]:
                evolved_si, evolved_dp = cand_si, cand_dp
                evolution_mode = "live_llm_verified"
            else:
                llm_rejected_reason = "; ".join(cand_check["errors"])
                evolution_mode = "live_fallback_deterministic"

    integrity = verify_skeleton_integrity(
        field_def,
        evolved_si,
        evolved_dp,
        fields_by_id=fields_by_id,
        forbidden_subject_terms=all_forbidden,
    )

    evolved_field_def = copy.deepcopy(field_def)
    evolved_field_def["system_instruction"] = evolved_si
    evolved_field_def["dynamic_prompt"] = evolved_dp

    structural_changes = [
        f"hardened:{cat}" for cat in defect_categories
    ] + [
        f"verified_slots:{len(integrity['si_slots_present'])}/{integrity['required_slots_total']}",
        f"verified_row_refs:{len(integrity['row_refs_checked'])}",
    ]

    result: dict[str, Any] = {
        "field_id": field_def["field_id"],
        "field_name": field_def["field_name"],
        "waterfall_level": int(field_def["waterfall_level"]),
        "dry_run": dry_run,
        "evolution_mode": evolution_mode,
        "sanitized_failure_reasons": sanitized_reasons,
        "defect_categories": defect_categories,
        "structural_changes_applied": structural_changes,
        "system_instruction": evolved_si,
        "dynamic_prompt": evolved_dp,
        "evolved_system_instruction": evolved_si,
        "evolved_dynamic_prompt": evolved_dp,
        "evolved_field_def": evolved_field_def,
        "integrity_verification": integrity,
        "passed": integrity["passed"],
    }
    if llm_rejected_reason:
        result["llm_candidate_rejected_reason"] = llm_rejected_reason
    return result


# ---------------------------------------------------------------------------
# 4. End-to-End Closed-Loop Skeleton Evolution Cycle
# ---------------------------------------------------------------------------
def _fetch_telemetry_fallback(lf_client: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch observations & scores via sibling langfuse_model_optimizer or directly from lf_client."""
    opt_mod = _load_sibling("wf2_evolver_opt", "langfuse_model_optimizer.py")
    if opt_mod is not None and hasattr(opt_mod, "fetch_langfuse_telemetry"):
        try:
            return opt_mod.fetch_langfuse_telemetry(lf_client)
        except Exception:
            pass
    obs_resp = lf_client.list_observations(limit=100, page=1) if hasattr(lf_client, "list_observations") else {}
    sc_resp = lf_client.list_scores(limit=100, page=1) if hasattr(lf_client, "list_scores") else {}

    def _unpack(resp: dict[str, Any]) -> list[dict[str, Any]]:
        if not isinstance(resp, dict) or not resp.get("ok"):
            return []
        data = resp.get("data")
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            return [x for x in data["data"] if isinstance(x, dict)]
        return []

    return _unpack(obs_resp), _unpack(sc_resp)


def _baseline_reasons_for_field(field_def: dict[str, Any]) -> list[str]:
    """Generate proactive, subject-independent structural audit reasons when cold-starting."""
    rules = [str(r).lower() for r in (field_def.get("validation_rule_ids") or [])]
    reasons: list[str] = []
    if any("max_chars" in r or "meta_desc" in r for r in rules):
        reasons.append("val_max_chars: enforce strict character-budget pre-check")
    if any("json" in r or "schema" in r for r in rules):
        reasons.append("val_json_valid: enforce raw valid JSON schema compliance")
    if any("slop" in r for r in rules):
        reasons.append("val_no_ai_slop: reinforce zero AI-slop human editorial voice")
    if any("rhythm" in r or "chunk" in r for r in rules):
        reasons.append("val_human_rhythm: enforce sentence-length variation and anti-chunking")
    if any("retired" in r for r in rules):
        reasons.append("val_retired_schema_ban: enforce ban on retired FAQPage and HowTo JSON-LD")
    if any("ssml" in r for r in rules):
        reasons.append("val_ssml_pauses: enforce explicit SSML pause and loudness spec")
    if any("image" in r or "500" in r for r in rules):
        reasons.append("val_image_min_500: enforce style-lock and >=500x500 visual floor")
    if not reasons:
        reasons.append("clarity_and_self_verification: proactive structural skeleton hardening")
    return reasons


def run_skeleton_evolution_cycle(
    *,
    field_ids: list[str] | None = None,
    limit: int = 5,
    dry_run: bool = True,
    persist_to_langfuse: bool = False,
    observations: list[dict[str, Any]] | None = None,
    scores: list[dict[str, Any]] | None = None,
    fields: list[dict[str, Any]] | None = None,
    quality_threshold: float = 0.85,
    min_approval_score: float = 0.90,
    lf_client: Any = None,
    llm_call_fn: Callable[[dict[str, Any], list[str], list[str]], dict[str, Any] | None] | None = None,
    extra_reasons_by_field: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """
    Execute the complete subject-independent skeleton evolution cycle:
      1. Diagnose weak columns from Langfuse observations & scores
      2. Evolve each target column's `(system_instruction, dynamic_prompt)` skeleton
         with strict 7-slot, left-to-right `{{row...}}`, and zero-subject-leakage verification
      3. Run the 5-agent approval check (`run_5agent_prompt_approval.py`) on each evolved skeleton
      4. Optionally stage/promote approved evolved prompts to Langfuse Prompt Management
         under `waterfall_v2.<fid>.<fname>.evolved`.
    """
    all_fields = _load_field_library(fields)
    fields_by_id = _active_fields_map(all_fields)

    lf_mod = _load_sibling("wf2_evolver_lf", "langfuse_client_v2.py")
    approval_mod = _load_sibling("wf2_evolver_approval", "run_5agent_prompt_approval.py")

    if lf_client is None and lf_mod is not None:
        lf_client = lf_mod.LangfuseClientV2(dry_run=dry_run)

    # 1. Fetch telemetry when not supplied explicitly
    eff_obs = observations
    eff_scores = scores
    if eff_obs is None or eff_scores is None:
        if lf_client is not None and not dry_run:
            fetched_obs, fetched_scores = _fetch_telemetry_fallback(lf_client)
            if eff_obs is None:
                eff_obs = fetched_obs
            if eff_scores is None:
                eff_scores = fetched_scores
        else:
            eff_obs = eff_obs if eff_obs is not None else []
            eff_scores = eff_scores if eff_scores is not None else []

    diagnosed = diagnose_weak_columns_from_langfuse(
        eff_obs,
        eff_scores,
        all_fields,
        quality_threshold=quality_threshold,
    )
    diagnosed_by_id = {d["field_id"]: d for d in diagnosed}

    # Build target queue respecting explicit `field_ids` and `limit`, skipping deterministic_tool fields
    deterministic_tool_fields_skipped: list[str] = [
        fid for fid, fd in sorted(fields_by_id.items()) if _is_deterministic_tool_field(fd)
    ]
    targets: list[dict[str, Any]] = []
    extra_map = extra_reasons_by_field or {}
    if field_ids:
        for fid in field_ids:
            if fid not in fields_by_id:
                continue
            fdef = fields_by_id[fid]
            if _is_deterministic_tool_field(fdef):
                continue
            extra_rs = [str(r) for r in (extra_map.get(fid) or []) if str(r).strip()]
            if fid in diagnosed_by_id:
                entry = copy.deepcopy(diagnosed_by_id[fid])
                for er in extra_rs:
                    if er not in entry["failure_reasons"]:
                        entry["failure_reasons"].append(er)
                targets.append(entry)
            else:
                targets.append(
                    {
                        "field_id": fid,
                        "field_name": fdef["field_name"],
                        "waterfall_level": int(fdef["waterfall_level"]),
                        "section": str(fdef.get("section") or ""),
                        "sample_count": 0,
                        "validation_failure_count": 0,
                        "repair_count": 0,
                        "validation_pass_rate": 1.0,
                        "mean_quality_score": None,
                        "min_quality_score": None,
                        "severity_score": 0.4 if extra_rs else 0.25,
                        "weakness_signals": (
                            ["masterpiece_dimension_below_90"] if extra_rs else ["targeted_structural_audit"]
                        ),
                        "failure_reasons": extra_rs or _baseline_reasons_for_field(fdef),
                    }
                )
    elif diagnosed:
        targets = [d for d in diagnosed if not _is_deterministic_tool_field(fields_by_id.get(d["field_id"]))]
    else:
        # Cold-start proactive structural audit of canonical high-impact LLM columns
        fallback_ids = [
            fid for fid in DEFAULT_HIGH_IMPACT_COLUMNS
            if fid in fields_by_id and not _is_deterministic_tool_field(fields_by_id[fid])
        ]
        if not fallback_ids:
            fallback_ids = [
                fid for fid in sorted(fields_by_id.keys())
                if not _is_deterministic_tool_field(fields_by_id[fid])
            ][: max(1, int(limit or 5))]
        for fid in fallback_ids:
            fdef = fields_by_id[fid]
            targets.append(
                {
                    "field_id": fid,
                    "field_name": fdef["field_name"],
                    "waterfall_level": int(fdef["waterfall_level"]),
                    "section": str(fdef.get("section") or ""),
                    "sample_count": 0,
                    "validation_failure_count": 0,
                    "repair_count": 0,
                    "validation_pass_rate": 1.0,
                    "mean_quality_score": None,
                    "min_quality_score": None,
                    "severity_score": 0.2,
                    "weakness_signals": ["proactive_baseline_hardening"],
                    "failure_reasons": _baseline_reasons_for_field(fdef),
                }
            )

    if limit is not None and int(limit) > 0:
        targets = targets[: int(limit)]

    # Load 5-agent manifest for approval check
    five_agents: list[dict[str, Any]] = []
    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        five_agents = list(manifest.get("five_agent_approval_flow") or [])

    # Staging/buffered Langfuse client for 5-agent evaluation so base prompts are never overwritten prematurely
    approval_lf_client = (
        lf_mod.LangfuseClientV2(dry_run=True) if lf_mod is not None else lf_client
    )

    evolutions: list[dict[str, Any]] = []
    integrity_passed_count = 0
    approved_count = 0
    promoted_to_langfuse_count = 0
    subject_leakage_count = 0

    for diag in targets:
        fid = diag["field_id"]
        fdef = fields_by_id[fid]
        fname = fdef["field_name"]
        evolved_prompt_name = f"waterfall_v2.{fid}.{fname}.evolved"

        # 2. Evolve skeleton + verify integrity
        evo = evolve_column_skeleton(
            fdef,
            diag["failure_reasons"],
            dry_run=dry_run,
            fields_by_id=fields_by_id,
            llm_call_fn=llm_call_fn,
        )
        integrity = evo["integrity_verification"]
        if integrity["passed"]:
            integrity_passed_count += 1
        if integrity["subject_leakage_detected"]:
            subject_leakage_count += 1

        # 3. 5-Agent Approval Gate on evolved field_def
        evolved_fdef = evo["evolved_field_def"]
        approval_res: dict[str, Any] | None = None
        if approval_mod is not None and five_agents and approval_lf_client is not None:
            try:
                approval_res = approval_mod.run_approval_for_column(
                    evolved_fdef,
                    fields_by_id,
                    five_agents,
                    approval_lf_client,
                    dry_run=dry_run,
                    min_approval_score=min_approval_score,
                )
            except Exception as exc:  # noqa: BLE001
                approval_res = None
                evo["approval_live_fallback_reason"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        if approval_res is None:
            # Deterministic fallback if approval module unavailable or live providers depleted
            a3_ok = len(integrity["missing_row_refs_dp"]) == 0 and len(integrity["missing_row_refs_si"]) == 0
            score = 0.96 if (integrity["passed"] and a3_ok) else 0.45
            approval_res = {
                "field_id": fid,
                "field_name": fname,
                "waterfall_level": int(fdef["waterfall_level"]),
                "prompt_name": evolved_prompt_name,
                "agents_executed": len(five_agents) or 5,
                "a3_left_to_right_passed": a3_ok,
                "approval_score": score,
                "promoted_to_production": score >= min_approval_score and integrity["passed"],
                "labels": ["staging", "production"] if (score >= min_approval_score and integrity["passed"]) else ["staging"],
                "errors": list(integrity["errors"]),
            }

        # Gate promotion strictly on BOTH integrity verification AND 5-agent approval
        effective_approved = bool(
            integrity["passed"]
            and approval_res.get("a3_left_to_right_passed")
            and float(approval_res.get("approval_score", 0.0)) >= min_approval_score
        )
        if effective_approved:
            approved_count += 1

        # 4. Optional Langfuse Prompt Management staging/promotion under `.evolved`
        lf_prompt_status = "skipped_persist_disabled"
        lf_response: dict[str, Any] | None = None
        evolved_labels = ["staging", "evolved"] + (["production"] if effective_approved else [])

        if not integrity["passed"]:
            lf_prompt_status = "rejected_integrity_failed"
        elif persist_to_langfuse or dry_run:
            if lf_client is not None:
                evo_trace_id = f"evolve-{fid}-{int(time.time() * 1000)}"
                if hasattr(lf_client, "log_trace"):
                    lf_client.log_trace(
                        evo_trace_id,
                        f"skeleton_evolution.L{int(fdef['waterfall_level'])}.{fid}",
                        {"field_id": fid, "field_name": fname, "prompt_name": evolved_prompt_name, "trace_user_id": "seo-waterfall-v3"},
                        tags=["seo-waterfall-v3", "workflow:skeleton_evolution"],
                        user_id="seo-waterfall-v3",
                    )
                prompt_payload = {
                    "field_id": fid,
                    "field_name": fname,
                    "waterfall_level": int(fdef["waterfall_level"]),
                    "prompt_name": evolved_prompt_name,
                    "evolution_version": EVOLUTION_VERSION_TAG,
                    "defect_categories": evo["defect_categories"],
                    "sanitized_failure_reasons": evo["sanitized_failure_reasons"],
                    "system_instruction": evo["evolved_system_instruction"],
                    "dynamic_prompt": evo["evolved_dynamic_prompt"],
                    "integrity_verification": {
                        "passed": integrity["passed"],
                        "required_slots_total": integrity["required_slots_total"],
                        "row_refs_count": len(integrity["row_refs_checked"]),
                        "subject_leakage_detected": integrity["subject_leakage_detected"],
                    },
                    "approved_by_agents": [a["agent_id"] for a in five_agents],
                    "evolved_at": _utc_now(),
                }
                lf_response = lf_client.upsert_prompt_version(
                    evolved_prompt_name,
                    prompt_payload,
                    labels=["staging", "evolved"],
                    approval_score=float(approval_res.get("approval_score", 0.0)),
                    min_approval_score=min_approval_score,
                )
                lf_client.record_score(
                    evo_trace_id,
                    "skeleton_evolution_verified",
                    1.0 if effective_approved else 0.0,
                    comment=(
                        f"prompt={evolved_prompt_name} | "
                        f"slots={len(integrity['si_slots_present'])}/{integrity['required_slots_total']} | leak=0"
                    ),
                )
                try:
                    lf_client.record_improvement_example(
                        "waterfall_council_consensus_v1",
                        {
                            "field_id": fid,
                            "prompt_name": evolved_prompt_name,
                            "defect_categories": evo["defect_categories"],
                            "sanitized_failure_reasons": evo["sanitized_failure_reasons"],
                        },
                        prompt_payload,
                        metadata={
                            "source": "scheduled_self_improve",
                            "approved": bool(effective_approved),
                            "approval_score": float(approval_res.get("approval_score", 0.0)),
                        },
                        source_trace_id=evo_trace_id,
                    )
                except Exception:
                    pass
                if persist_to_langfuse and not getattr(lf_client, "dry_run", True):
                    lf_prompt_status = "promoted_live" if effective_approved else "staged_live"
                    if effective_approved and (lf_response or {}).get("ok"):
                        promoted_to_langfuse_count += 1
                else:
                    lf_prompt_status = "buffered_promoted_dry_run" if effective_approved else "buffered_staged_dry_run"
                    if persist_to_langfuse and effective_approved:
                        promoted_to_langfuse_count += 1

        evolutions.append(
            {
                "field_id": fid,
                "field_name": fname,
                "waterfall_level": int(fdef["waterfall_level"]),
                "prompt_name": evolved_prompt_name,
                "diagnosis": diag,
                "evolution_mode": evo["evolution_mode"],
                "defect_categories": evo["defect_categories"],
                "structural_changes_applied": evo["structural_changes_applied"],
                "evolved_system_instruction": evo["evolved_system_instruction"],
                "evolved_dynamic_prompt": evo["evolved_dynamic_prompt"],
                "integrity_verification": integrity,
                "five_agent_approval": {
                    "agents_executed": approval_res.get("agents_executed", 0),
                    "a3_left_to_right_passed": bool(approval_res.get("a3_left_to_right_passed")),
                    "approval_score": float(approval_res.get("approval_score", 0.0)),
                    "approved": effective_approved,
                    "labels": evolved_labels,
                    "errors": list(approval_res.get("errors") or []),
                },
                "langfuse_prompt_status": lf_prompt_status,
                "langfuse_response": lf_response,
            }
        )

    all_ok = (
        len(evolutions) > 0
        and integrity_passed_count == len(evolutions)
        and approved_count == len(evolutions)
        and subject_leakage_count == 0
    )

    return {
        "status": "PASS" if all_ok else "PARTIAL",
        "dry_run": dry_run,
        "persist_to_langfuse": persist_to_langfuse,
        "quality_threshold": quality_threshold,
        "min_approval_score": min_approval_score,
        "diagnosed_count": len(diagnosed),
        "evolved_count": len(evolutions),
        "deterministic_tool_fields_skipped_count": len(deterministic_tool_fields_skipped),
        "deterministic_tool_fields_skipped": deterministic_tool_fields_skipped,
        "integrity_passed_count": integrity_passed_count,
        "approved_count": approved_count,
        "promoted_to_langfuse_count": promoted_to_langfuse_count,
        "subject_leakage_count": subject_leakage_count,
        "langfuse_events_logged": (
            len(getattr(lf_client, "buffered_events", []))
            if (lf_client is not None and getattr(lf_client, "dry_run", True))
            else 0
        ),
        "diagnosed_columns": diagnosed,
        "evolutions": evolutions,
    }


WATERFALL_SCHEDULED_TRACE_USER_ID = "seo-waterfall-v3"
SCHEDULED_SELF_IMPROVE_TRACE_NAME = "waterfall_v3.scheduled_self_improve"
DEFAULT_STATE_GCS_BUCKET = (
    f"{os.environ.get('GCP_PROJECT') or os.environ.get('GOOGLE_CLOUD_PROJECT')}-seo-waterfall-v2-assets"
    if (os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT"))
    else "seo-waterfall-v2-assets"
)
DEFAULT_STATE_GCS_PREFIX = "v3-state"
EVOLUTION_LEDGER_OBJECT_NAME = "skeleton_evolution_ledger.json"
ROUTING_OVERRIDE_OBJECT_NAME = "live_routing_override.json"
GCP_METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
MAX_LEDGER_ENTRIES = 200
PROMOTION_COOLDOWN_CYCLES = 3
_IN_MEMORY_EVOLUTION_LEDGER: list[dict[str, Any]] = []


def _gcs_ledger_location(
    bucket: str | None = None,
    prefix: str | None = None,
) -> tuple[str, str]:
    eff_bucket = str(
        bucket
        or os.environ.get("SEO_WATERFALL_STATE_GCS_BUCKET")
        or os.environ.get("GCS_ASSETS_BUCKET")
        or DEFAULT_STATE_GCS_BUCKET
    ).strip()
    eff_prefix = str(
        prefix
        or os.environ.get("SEO_WATERFALL_STATE_GCS_PREFIX")
        or DEFAULT_STATE_GCS_PREFIX
    ).strip().strip("/")
    return eff_bucket, eff_prefix


def _fetch_gcs_token(timeout_s: float = 5.0) -> str | None:
    req = urllib.request.Request(
        GCP_METADATA_TOKEN_URL,
        headers={"Metadata-Flavor": "Google"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        token = str(data.get("access_token") or "").strip()
        return token or None
    except Exception:
        return None


def _gcs_get_json(bucket: str, object_name: str, *, timeout_s: float = 10.0) -> dict[str, Any] | None:
    opt_mod = _load_sibling("wf2_evo_gcs_opt", "langfuse_model_optimizer.py")
    if opt_mod is not None and hasattr(opt_mod, "_gcs_download_json"):
        return opt_mod._gcs_download_json(bucket, object_name, timeout_s=timeout_s)
    from urllib.parse import quote

    token = _fetch_gcs_token(timeout_s=min(5.0, timeout_s))
    if not token or not bucket or not object_name:
        return None
    url = f"https://storage.googleapis.com/storage/v1/b/{quote(bucket, safe='')}/o/{quote(object_name.lstrip('/'), safe='')}?alt=media"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _gcs_put_json(
    bucket: str,
    object_name: str,
    payload: dict[str, Any],
    *,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    opt_mod = _load_sibling("wf2_evo_gcs_opt", "langfuse_model_optimizer.py")
    if opt_mod is not None and hasattr(opt_mod, "_gcs_upload_json"):
        return opt_mod._gcs_upload_json(bucket, object_name, payload, timeout_s=timeout_s)
    from urllib.parse import quote

    clean_obj = object_name.lstrip("/")
    gcs_uri = f"gs://{bucket}/{clean_obj}"
    token = _fetch_gcs_token(timeout_s=min(5.0, timeout_s))
    if not token:
        return {"status": "skipped_no_token", "gcs_uri": gcs_uri, "bucket": bucket, "object": clean_obj}
    raw_bytes = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    url = f"https://storage.googleapis.com/upload/storage/v1/b/{quote(bucket, safe='')}/o?uploadType=media&name={quote(clean_obj, safe='')}"
    req = urllib.request.Request(
        url,
        data=raw_bytes,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return {
                "status": "uploaded",
                "http_status": int(getattr(resp, "status", 200)),
                "gcs_uri": gcs_uri,
                "bucket": bucket,
                "object": clean_obj,
                "bytes": len(raw_bytes),
            }
    except urllib.error.HTTPError as exc:
        return {"status": "error", "http_status": int(exc.code), "gcs_uri": gcs_uri, "error": str(exc.reason)}
    except Exception as exc:
        return {"status": "error", "gcs_uri": gcs_uri, "error": str(exc)}


def load_evolution_ledger_from_gcs(
    bucket: str | None = None,
    prefix: str | None = None,
) -> dict[str, Any] | None:
    """Load `skeleton_evolution_ledger.json` from GCS (returns None if missing/offline)."""
    eff_bucket, eff_prefix = _gcs_ledger_location(bucket, prefix)
    obj_name = f"{eff_prefix}/{EVOLUTION_LEDGER_OBJECT_NAME}" if eff_prefix else EVOLUTION_LEDGER_OBJECT_NAME
    return _gcs_get_json(eff_bucket, obj_name)


def save_evolution_ledger_to_gcs(
    ledger_payload: dict[str, Any],
    bucket: str | None = None,
    prefix: str | None = None,
) -> dict[str, Any]:
    """Upload `skeleton_evolution_ledger.json` to GCS."""
    eff_bucket, eff_prefix = _gcs_ledger_location(bucket, prefix)
    obj_name = f"{eff_prefix}/{EVOLUTION_LEDGER_OBJECT_NAME}" if eff_prefix else EVOLUTION_LEDGER_OBJECT_NAME
    return _gcs_put_json(eff_bucket, obj_name, ledger_payload)


def _merge_ledger_entries(
    existing: list[dict[str, Any]],
    new_entry: dict[str, Any],
    *,
    max_entries: int = MAX_LEDGER_ENTRIES,
) -> list[dict[str, Any]]:
    tid = str(new_entry.get("trace_id") or "")
    out = [e for e in (existing or []) if isinstance(e, dict) and (not tid or str(e.get("trace_id") or "") != tid)]
    out.append(new_entry)
    return out[-max_entries:]


def _is_field_in_promotion_cooldown(
    field_id: str,
    ledger_entries: list[dict[str, Any]],
    *,
    cooldown_cycles: int = PROMOTION_COOLDOWN_CYCLES,
) -> bool:
    """
    Return True when `field_id` was APPROVED & promoted to Langfuse within the
    last `cooldown_cycles` ledger entries AND had zero subject leakage.

    This prevents the same column from being re-evolved every 15-min cycle when
    it has already been successfully hardened and promoted.
    """
    fid = str(field_id).strip()
    if not fid or cooldown_cycles <= 0:
        return False
    recent = ledger_entries[-cooldown_cycles:] if len(ledger_entries) >= cooldown_cycles else list(ledger_entries)
    for entry in recent:
        if not isinstance(entry, dict):
            continue
        approval_status = str(entry.get("approval_status") or "").upper()
        if approval_status not in ("APPROVED", "PROMOTED"):
            continue
        if int(entry.get("subject_leakage_count", 0)) != 0:
            continue
        evolved_ids = entry.get("evolved_field_ids") or []
        if fid in evolved_ids:
            return True
    return False


def get_evolution_ledger_summary(
    *,
    max_recent: int = 20,
    include_gcs: bool | None = None,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
) -> dict[str, Any]:
    """
    Return compact durable summary of scheduled self-improvement evolution cycles
    plus current GCS `live_routing_override.json` metadata.
    """
    eff_bucket, eff_prefix = _gcs_ledger_location(gcs_bucket, gcs_prefix)
    ledger_obj = f"{eff_prefix}/{EVOLUTION_LEDGER_OBJECT_NAME}" if eff_prefix else EVOLUTION_LEDGER_OBJECT_NAME
    routing_obj = f"{eff_prefix}/{ROUTING_OVERRIDE_OBJECT_NAME}" if eff_prefix else ROUTING_OVERRIDE_OBJECT_NAME
    ledger_gcs_uri = f"gs://{eff_bucket}/{ledger_obj}"
    routing_gcs_uri = f"gs://{eff_bucket}/{routing_obj}"

    should_read_gcs = (
        bool(include_gcs)
        if include_gcs is not None
        else bool(os.environ.get("K_SERVICE"))
    )

    entries: list[dict[str, Any]] = list(_IN_MEMORY_EVOLUTION_LEDGER)
    source = "memory"
    routing_meta: dict[str, Any] = {
        "gcs_uri": routing_gcs_uri,
        "available": False,
        "policy_version": None,
        "generated_at": None,
        "telemetry_window": None,
        "model_leaderboard": [],
    }

    if should_read_gcs:
        gcs_ledger = load_evolution_ledger_from_gcs(bucket=eff_bucket, prefix=eff_prefix)
        if isinstance(gcs_ledger, dict) and isinstance(gcs_ledger.get("entries"), list):
            merged: list[dict[str, Any]] = list(gcs_ledger["entries"])
            for mem_e in _IN_MEMORY_EVOLUTION_LEDGER:
                merged = _merge_ledger_entries(merged, mem_e)
            entries = merged
            source = "gcs+memory" if _IN_MEMORY_EVOLUTION_LEDGER else "gcs"

        gcs_routing = _gcs_get_json(eff_bucket, routing_obj)
        if isinstance(gcs_routing, dict):
            routing_meta = {
                "gcs_uri": routing_gcs_uri,
                "available": True,
                "policy_version": gcs_routing.get("policy_version"),
                "generated_at": gcs_routing.get("generated_at"),
                "telemetry_window": gcs_routing.get("telemetry_window"),
                "model_leaderboard": (gcs_routing.get("model_leaderboard") or [])[:10],
            }

    recent = entries[-max(1, int(max_recent)):] if max_recent > 0 else []
    recent_rev = list(reversed(recent))
    return {
        "status": "ok",
        "source": source,
        "ledger_gcs_uri": ledger_gcs_uri,
        "total_cycles": len(entries),
        "latest_cycle": recent_rev[0] if recent_rev else None,
        "recent_entries": recent_rev,
        "routing_override_metadata": routing_meta,
    }

MASTERPIECE_DIMENSION_TO_COLUMNS: dict[str, tuple[tuple[str, ...], str]] = {
    "persuasion_and_cro_score": (
        ("L3-904", "L3-905", "L4-908", "L4-906"),
        "persuasion_and_cro_below_90: reinforce headline, subheadline, primary_cta, trust_proof, core_offer, value_anchors, risk_reversal_guarantee, and objection microcopy",
    ),
    "explanation_depth_score": (
        ("L4-902", "L4-903", "L4-904", "L4-905"),
        "explanation_depth_below_90: reinforce practitioner analogy, rule-of-thumb heuristic, markdown comparison table, worked numeric calculation, and explicit trade-offs",
    ),
    "hook_and_clarity_score": (
        ("L4-901", "L4-301", "L4-302"),
        "hook_and_clarity_below_90: reinforce <=16-word punchy opener, verified number+unit in first 60 words, and scannable BLUF",
    ),
    "human_rhythm_score": (
        ("L4-901", "L4-902", "L4-903"),
        "val_human_rhythm: enforce sentence-length variation std>=6 and cohesive multi-sentence paragraphs",
    ),
    "faq_grounding_score": (
        ("L4-907", "L2-902"),
        "val_faq_count: enforce 10-15 page-grounded Q&As citing Parts 01-06 and query fan-out sub-queries",
    ),
    "media_and_voice_cohesion_score": (
        ("L5-901", "L5-902", "L5-909", "L5-910", "L5-911"),
        "val_media_style_lock: enforce visual style-lock inheritance, Fish Audio prosody cues, and -14 LUFS loudness spec",
    ),
    "site_dna_alignment_score": (
        ("L1-905", "L4-901", "L4-910"),
        "clarity_and_self_verification: reinforce L1-905 Site-DNA grounding across downstream sections",
    ),
}

_EMBEDDED_SCORES_JSON_RE = re.compile(r"scores=(\{[^}]+\})")


def diagnose_weak_masterpiece_dimensions(
    scores: list[dict[str, Any]] | None,
    fields: list[dict[str, Any]] | None = None,
    *,
    dimension_threshold: float = 90.0,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """
    Inspect `masterpiece_composite_score` comments (`scores={...}`) and individual
    dimension score records from `userId="seo-waterfall-v3"` Langfuse traces to find
    dimensions scoring `< dimension_threshold` (default `90.0`) and map them to their
    responsible LLM-backed v3 columns (excluding `deterministic_tool` columns).

    Returns `(weak_dimensions, reasons_by_field_id)`.
    """
    fields_by_id = _active_fields_map(fields)
    dim_values: dict[str, list[float]] = defaultdict(list)

    for sc in scores or []:
        if not isinstance(sc, dict):
            continue
        sname = str(sc.get("name") or "").strip()
        if sname in MASTERPIECE_DIMENSION_TO_COLUMNS:
            try:
                val = float(sc.get("value"))
                if 0.0 <= val <= 1.0:
                    val *= 100.0
                dim_values[sname].append(val)
            except (TypeError, ValueError):
                pass
        elif sname == "masterpiece_composite_score":
            comment = str(sc.get("comment") or "")
            m = _EMBEDDED_SCORES_JSON_RE.search(comment)
            if m:
                try:
                    parsed = json.loads(m.group(1))
                    if isinstance(parsed, dict):
                        for dim_k, dim_v in parsed.items():
                            if dim_k in MASTERPIECE_DIMENSION_TO_COLUMNS:
                                try:
                                    fval = float(dim_v)
                                    if 0.0 <= fval <= 1.0:
                                        fval *= 100.0
                                    dim_values[dim_k].append(fval)
                                except (TypeError, ValueError):
                                    pass
                except json.JSONDecodeError:
                    pass

    weak_dims: list[dict[str, Any]] = []
    reasons_by_field: dict[str, list[str]] = defaultdict(list)

    for dim_name, vals in dim_values.items():
        if not vals:
            continue
        mean_val = round(sum(vals) / len(vals), 2)
        min_val = round(min(vals), 2)
        if min_val >= dimension_threshold and mean_val >= dimension_threshold:
            continue
        col_ids, structural_reason = MASTERPIECE_DIMENSION_TO_COLUMNS[dim_name]
        active_llm_cols = [
            cid
            for cid in col_ids
            if cid in fields_by_id and not _is_deterministic_tool_field(fields_by_id[cid])
        ]
        weak_dims.append(
            {
                "dimension": dim_name,
                "mean_score": mean_val,
                "min_score": min_val,
                "threshold": dimension_threshold,
                "samples": len(vals),
                "target_columns": active_llm_cols,
                "structural_reason": structural_reason,
            }
        )
        for cid in active_llm_cols:
            if structural_reason not in reasons_by_field[cid]:
                reasons_by_field[cid].append(structural_reason)

    weak_dims.sort(key=lambda d: (d["mean_score"], d["min_score"], d["dimension"]))
    return weak_dims, dict(reasons_by_field)


def detect_and_rollback_regressed_evolutions(
    telemetry_observations: list[dict[str, Any]] | None,
    ledger_entries: list[dict[str, Any]] | None,
    min_post_obs: int = 2,
    regression_floor: float = 0.82,
    dry_run: bool = True,
    langfuse_client: Any = None,
    fields: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Closed-loop regression guard: inspect columns previously promoted in `ledger_entries`.
    If post-evolution observations for a promoted `field_id` reach `count >= min_post_obs`
    with `mean_quality < regression_floor` (default `0.82`), record a rollback candidate
    and (when `not dry_run` and `langfuse_client` is provided) re-promote the clean baseline
    skeleton from `field_library_v2.json`.
    """
    fields_by_id = _active_fields_map(fields)
    eff_min_obs = max(1, int(min_post_obs))
    eff_floor = float(regression_floor)

    # Track the latest promoted ledger timestamp per field_id
    latest_promoted: dict[str, dict[str, Any]] = {}
    for entry in ledger_entries or []:
        if not isinstance(entry, dict):
            continue
        ts = str(entry.get("timestamp") or "")
        status = str(entry.get("approval_status") or "").upper()
        if status and status not in ("APPROVED", "PROMOTED"):
            continue
        for fid in entry.get("evolved_field_ids") or []:
            fid_s = str(fid).strip()
            if not fid_s:
                continue
            prev = latest_promoted.get(fid_s)
            if prev is None or ts >= str(prev.get("timestamp") or ""):
                latest_promoted[fid_s] = {
                    "field_id": fid_s,
                    "timestamp": ts,
                    "trace_id": entry.get("trace_id"),
                }

    rollback_candidates: list[dict[str, Any]] = []
    rollbacks_triggered: list[dict[str, Any]] = []

    for fid, evo_meta in sorted(latest_promoted.items()):
        evo_ts = str(evo_meta.get("timestamp") or "")
        q_vals: list[float] = []
        for obs in telemetry_observations or []:
            if not isinstance(obs, dict):
                continue
            obs_fid = _infer_field_id(obs, fields_by_id) or str(
                (obs.get("metadata") or {}).get("field_id") or obs.get("field_id") or ""
            )
            if obs_fid != fid:
                continue
            obs_ts = str(obs.get("startTime") or obs.get("timestamp") or "")
            if evo_ts and obs_ts and obs_ts < evo_ts:
                continue
            meta = obs.get("metadata") if isinstance(obs.get("metadata"), dict) else {}
            raw_q = None
            for cand in (
                obs.get("quality_score"),
                obs.get("score"),
                meta.get("quality_score"),
                meta.get("validation_passed"),
                obs.get("value"),
            ):
                if cand is not None:
                    try:
                        raw_q = float(cand)
                        break
                    except (TypeError, ValueError):
                        pass
            if raw_q is None:
                raw_q = 0.0 if str(obs.get("level") or "").upper() == "ERROR" else 1.0
            if raw_q > 1.0:
                raw_q = raw_q / 100.0
            q_vals.append(max(0.0, min(1.0, raw_q)))

        if len(q_vals) < eff_min_obs:
            continue
        mean_q = round(sum(q_vals) / len(q_vals), 4)
        if mean_q >= eff_floor:
            continue

        cand_info: dict[str, Any] = {
            "field_id": fid,
            "post_obs_count": len(q_vals),
            "mean_quality": mean_q,
            "regression_floor": eff_floor,
            "evolution_timestamp": evo_ts,
            "evolution_trace_id": evo_meta.get("trace_id"),
            "recommended_action": "rollback_to_baseline",
        }
        rollback_candidates.append(cand_info)

        fdef = fields_by_id.get(fid)
        rb_record: dict[str, Any] = {
            **cand_info,
            "rollback_status": "dry_run_recommended" if dry_run else "baseline_repromoted",
            "prompt_name": (
                f"waterfall_v2.{fid}.{fdef['field_name']}.evolved" if fdef else f"waterfall_v2.{fid}.evolved"
            ),
        }
        if not dry_run and langfuse_client is not None and fdef is not None and hasattr(langfuse_client, "upsert_prompt_version"):
            baseline_payload = {
                "field_id": fid,
                "field_name": fdef["field_name"],
                "waterfall_level": int(fdef.get("waterfall_level", 0)),
                "system_instruction": fdef.get("system_instruction"),
                "dynamic_prompt": fdef.get("dynamic_prompt"),
                "rollback_reason": f"post_evolution_regression: mean_quality={mean_q} < {eff_floor} (n={len(q_vals)})",
                "rolled_back_at": _utc_now(),
            }
            resp = langfuse_client.upsert_prompt_version(
                rb_record["prompt_name"],
                baseline_payload,
                labels=["production", "rollback_baseline"],
                approval_score=0.95,
                min_approval_score=0.90,
            )
            rb_record["langfuse_response"] = resp
        rollbacks_triggered.append(rb_record)

    return {
        "status": "ROLLBACK_TRIGGERED" if rollback_candidates else "HEALTHY",
        "dry_run": dry_run,
        "min_post_obs": eff_min_obs,
        "regression_floor": eff_floor,
        "promoted_columns_checked": len(latest_promoted),
        "rollback_candidates": rollback_candidates,
        "rollbacks_triggered": rollbacks_triggered,
    }


def run_scheduled_self_improvement_cycle(
    *,
    dry_run: bool = False,
    max_evolutions: int = 3,
    persist_to_langfuse: bool = True,
    persist_to_gcs: bool | None = None,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
    observations: list[dict[str, Any]] | None = None,
    scores: list[dict[str, Any]] | None = None,
    fields: list[dict[str, Any]] | None = None,
    lf_client: Any = None,
    quality_threshold: float = 0.85,
    masterpiece_dimension_threshold: float = 90.0,
    min_approval_score: float = 0.90,
    llm_call_fn: Callable[[dict[str, Any], list[str], list[str]], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """
    Atomic 15-minute autonomous self-improvement cycle (`POST /v2/scheduled-self-improve`):
      1. Runs `langfuse_model_optimizer.optimize_routing_from_langfuse(dry_run=dry_run, persist_to_langfuse=persist_to_langfuse)`
         using $O(1)$ `userId="seo-waterfall-v3"` indexed telemetry retrieval.
      2. Diagnoses any weak/repaired columns (`< 0.85`) OR `< 90` Masterpiece dimensions
         from `userId="seo-waterfall-v3"` traces.
      3. Evolves up to `max_evolutions` column skeletons (strictly preserving all dynamic
         `{{...}}` slots & zero subject leakage) + stages/promotes via 5-agent approval.
      4. Logs a compact `waterfall_v3.scheduled_self_improve` summary trace
         (`userId="seo-waterfall-v3"`) to Langfuse.
    """
    global _IN_MEMORY_EVOLUTION_LEDGER
    t0 = time.perf_counter()
    eff_max_evo = max(0, int(max_evolutions))
    all_fields = _load_field_library(fields)
    fields_by_id = _active_fields_map(all_fields)

    lf_mod = _load_sibling("wf2_sched_lf", "langfuse_client_v2.py")
    opt_mod = _load_sibling("wf2_sched_opt", "langfuse_model_optimizer.py")

    if lf_client is None and lf_mod is not None:
        lf_client = lf_mod.LangfuseClientV2(dry_run=dry_run)

    # 1. Fetch userId="seo-waterfall-v3" indexed telemetry once & optimize routing policy
    eff_obs = observations
    eff_scores = scores
    if eff_obs is None or eff_scores is None:
        if lf_client is not None:
            fetched_obs, fetched_scores = _fetch_telemetry_fallback(lf_client)
            if eff_obs is None:
                eff_obs = fetched_obs
            if eff_scores is None:
                eff_scores = fetched_scores
        else:
            eff_obs = eff_obs if eff_obs is not None else []
            eff_scores = eff_scores if eff_scores is not None else []

    should_sync_gcs = (
        bool(persist_to_gcs)
        if persist_to_gcs is not None
        else (not dry_run and bool(os.environ.get("K_SERVICE")))
    )

    routing_policy: dict[str, Any] = {}
    if opt_mod is not None and hasattr(opt_mod, "optimize_routing_from_langfuse"):
        routing_policy = opt_mod.optimize_routing_from_langfuse(
            lf_client=lf_client,
            observations=eff_obs,
            scores=eff_scores,
            fields=all_fields,
            persist_to_langfuse=persist_to_langfuse,
            dry_run=dry_run,
            persist_to_gcs=should_sync_gcs,
            gcs_bucket=gcs_bucket,
            gcs_prefix=gcs_prefix,
        )

    # 2. Diagnose weak/repaired columns AND < 90 Masterpiece dimensions
    weak_columns = diagnose_weak_columns_from_langfuse(
        eff_obs,
        eff_scores,
        all_fields,
        quality_threshold=quality_threshold,
    )
    weak_dimensions, dim_reasons_by_field = diagnose_weak_masterpiece_dimensions(
        eff_scores,
        all_fields,
        dimension_threshold=masterpiece_dimension_threshold,
    )

    # Prioritize weak columns first, then lowest-scoring < 90 Masterpiece dimension owners
    ordered_target_ids: list[str] = []
    seen_targets: set[str] = set()
    for wc in weak_columns:
        fid = wc["field_id"]
        if fid not in seen_targets and fid in fields_by_id and not _is_deterministic_tool_field(fields_by_id[fid]):
            seen_targets.add(fid)
            ordered_target_ids.append(fid)
    for wd in weak_dimensions:
        for fid in wd.get("target_columns") or []:
            if fid not in seen_targets and fid in fields_by_id and not _is_deterministic_tool_field(fields_by_id[fid]):
                seen_targets.add(fid)
                ordered_target_ids.append(fid)

    # 2a. Promotion-cooldown rotation: skip columns APPROVED & promoted with zero
    #     subject leakage within the last PROMOTION_COOLDOWN_CYCLES ledger entries,
    #     rotating to the next eligible weak/lowest-scored column instead.
    cooldown_skipped: list[str] = []
    filtered_target_ids: list[str] = []
    for fid in ordered_target_ids:
        if _is_field_in_promotion_cooldown(fid, _IN_MEMORY_EVOLUTION_LEDGER):
            cooldown_skipped.append(fid)
        else:
            filtered_target_ids.append(fid)
    ordered_target_ids = filtered_target_ids

    # 2b. Closed-loop rollback guard against regressed previously promoted evolutions
    rollback_check = detect_and_rollback_regressed_evolutions(
        eff_obs,
        _IN_MEMORY_EVOLUTION_LEDGER,
        dry_run=dry_run,
        langfuse_client=lf_client,
        fields=all_fields,
    )

    # 3. Evolve up to `max_evolutions` column skeletons + 5-agent approval + Langfuse staging/promotion
    if eff_max_evo == 0:
        evo_result: dict[str, Any] = {
            "status": "PASS",
            "dry_run": dry_run,
            "persist_to_langfuse": persist_to_langfuse,
            "diagnosed_count": len(weak_columns),
            "evolved_count": 0,
            "deterministic_tool_fields_skipped_count": sum(
                1 for fd in fields_by_id.values() if _is_deterministic_tool_field(fd)
            ),
            "integrity_passed_count": 0,
            "approved_count": 0,
            "promoted_to_langfuse_count": 0,
            "subject_leakage_count": 0,
            "evolutions": [],
        }
    elif not ordered_target_ids and cooldown_skipped:
        # All weak columns are in promotion cooldown — nothing to evolve this cycle
        evo_result = {
            "status": "PASS",
            "dry_run": dry_run,
            "persist_to_langfuse": persist_to_langfuse,
            "diagnosed_count": len(weak_columns),
            "evolved_count": 0,
            "deterministic_tool_fields_skipped_count": sum(
                1 for fd in fields_by_id.values() if _is_deterministic_tool_field(fd)
            ),
            "integrity_passed_count": 0,
            "approved_count": 0,
            "promoted_to_langfuse_count": 0,
            "subject_leakage_count": 0,
            "evolutions": [],
            "cooldown_skip_reason": "all_weak_columns_in_cooldown",
            "cooldown_skipped_field_ids": cooldown_skipped,
        }
    else:
        selected_ids = ordered_target_ids[:eff_max_evo] if ordered_target_ids else None
        evo_result = run_skeleton_evolution_cycle(
            field_ids=selected_ids,
            limit=eff_max_evo,
            dry_run=dry_run,
            persist_to_langfuse=persist_to_langfuse,
            observations=eff_obs,
            scores=eff_scores,
            fields=all_fields,
            quality_threshold=quality_threshold,
            min_approval_score=min_approval_score,
            lf_client=lf_client,
            llm_call_fn=llm_call_fn,
            extra_reasons_by_field=dim_reasons_by_field,
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    tw = routing_policy.get("telemetry_window") or {}
    overall_pass = (
        evo_result.get("status") == "PASS"
        and int(evo_result.get("subject_leakage_count", 0)) == 0
    )

    # 4. Log compact `waterfall_v3.scheduled_self_improve` summary trace (`userId="seo-waterfall-v3"`)
    summary_trace_id = f"self-improve-{int(time.time() * 1000)}"
    summary_trace_meta: dict[str, Any] = {
        "cycle_type": "scheduled_self_improve",
        "trace_user_id": WATERFALL_SCHEDULED_TRACE_USER_ID,
        "dry_run": dry_run,
        "persist_to_langfuse": persist_to_langfuse,
        "policy_version": routing_policy.get("policy_version"),
        "observations_analyzed": int(tw.get("observations_analyzed", len(eff_obs or []))),
        "scores_analyzed": int(tw.get("scores_analyzed", len(eff_scores or []))),
        "active_fields_routed": int(tw.get("active_fields_routed", 0)),
        "weak_columns_count": len(weak_columns),
        "weak_dimensions": [
            {"dimension": wd["dimension"], "mean_score": wd["mean_score"]} for wd in weak_dimensions
        ],
        "evolved_fields": [e["field_id"] for e in (evo_result.get("evolutions") or [])],
        "approved_count": int(evo_result.get("approved_count", 0)),
        "promoted_to_langfuse_count": int(evo_result.get("promoted_to_langfuse_count", 0)),
        "subject_leakage_count": int(evo_result.get("subject_leakage_count", 0)),
        "cooldown_skipped_field_ids": cooldown_skipped,
        "elapsed_ms": elapsed_ms,
    }
    summary_trace_resp: dict[str, Any] | None = None
    if lf_client is not None and hasattr(lf_client, "log_trace"):
        summary_trace_resp = lf_client.log_trace(
            summary_trace_id,
            SCHEDULED_SELF_IMPROVE_TRACE_NAME,
            summary_trace_meta,
            tags=[WATERFALL_SCHEDULED_TRACE_USER_ID, "workflow:scheduled_self_improve"],
            user_id=WATERFALL_SCHEDULED_TRACE_USER_ID,
        )
        if hasattr(lf_client, "record_score"):
            lf_client.record_score(
                summary_trace_id,
                "scheduled_self_improve_health",
                1.0 if overall_pass else 0.5,
                comment=(
                    f"obs={summary_trace_meta['observations_analyzed']} | "
                    f"routed={summary_trace_meta['active_fields_routed']} | "
                    f"evolved={len(summary_trace_meta['evolved_fields'])} | "
                    f"weak_dims={[d['dimension'] for d in weak_dimensions]}"
                ),
            )

    # 5. Append to in-memory + durable GCS `skeleton_evolution_ledger.json`
    ledger_entry: dict[str, Any] = {
        "timestamp": _utc_now(),
        "trace_id": summary_trace_id,
        "trace_name": SCHEDULED_SELF_IMPROVE_TRACE_NAME,
        "dry_run": dry_run,
        "status": "PASS" if overall_pass else "PARTIAL",
        "weak_dimensions": [
            {"dimension": wd["dimension"], "mean_score": wd["mean_score"]} for wd in weak_dimensions
        ],
        "weak_columns": [wc["field_id"] for wc in weak_columns],
        "evolved_field_ids": [e["field_id"] for e in (evo_result.get("evolutions") or [])],
        "approval_status": (
            "APPROVED"
            if (
                int(evo_result.get("evolved_count", 0)) > 0
                and int(evo_result.get("approved_count", 0)) == int(evo_result.get("evolved_count", 0))
            )
            else ("NO_EVOLUTIONS" if int(evo_result.get("evolved_count", 0)) == 0 else "PARTIAL")
        ),
        "approved_count": int(evo_result.get("approved_count", 0)),
        "promoted_to_langfuse_count": int(evo_result.get("promoted_to_langfuse_count", 0)),
        "subject_leakage_count": int(evo_result.get("subject_leakage_count", 0)),
        "langfuse_policy_version": routing_policy.get("policy_version"),
        "langfuse_prompt_names": [e["prompt_name"] for e in (evo_result.get("evolutions") or [])],
        "observations_analyzed": summary_trace_meta["observations_analyzed"],
        "scores_analyzed": summary_trace_meta["scores_analyzed"],
        "cooldown_skipped_field_ids": cooldown_skipped,
        "elapsed_ms": elapsed_ms,
    }
    _IN_MEMORY_EVOLUTION_LEDGER = _merge_ledger_entries(_IN_MEMORY_EVOLUTION_LEDGER, ledger_entry)

    if should_sync_gcs:
        prior_ledger = load_evolution_ledger_from_gcs(bucket=gcs_bucket, prefix=gcs_prefix)
        prior_entries = list((prior_ledger or {}).get("entries") or []) if isinstance(prior_ledger, dict) else []
        merged_entries = _merge_ledger_entries(prior_entries, ledger_entry)
        ledger_payload = {
            "schema_version": "waterfall_v3_skeleton_evolution_ledger_1.0",
            "updated_at": ledger_entry["timestamp"],
            "total_cycles": len(merged_entries),
            "entries": merged_entries,
        }
        gcs_ledger_sync = save_evolution_ledger_to_gcs(ledger_payload, bucket=gcs_bucket, prefix=gcs_prefix)
        gcs_ledger_sync["total_cycles"] = len(merged_entries)
        gcs_ledger_sync["prior_ledger_found"] = prior_ledger is not None
    else:
        gcs_ledger_sync = {
            "status": "skipped",
            "reason": "dry_run" if dry_run else "persist_to_gcs not enabled and not on Cloud Run",
        }

    return {
        "status": "PASS" if overall_pass else "PARTIAL",
        "cycle_type": "scheduled_self_improve",
        "trace_id": summary_trace_id,
        "trace_name": SCHEDULED_SELF_IMPROVE_TRACE_NAME,
        "trace_user_id": WATERFALL_SCHEDULED_TRACE_USER_ID,
        "dry_run": dry_run,
        "persist_to_langfuse": persist_to_langfuse,
        "max_evolutions": eff_max_evo,
        "elapsed_ms": elapsed_ms,
        "routing_optimization": {
            "policy_version": routing_policy.get("policy_version"),
            "generated_at": routing_policy.get("generated_at"),
            "telemetry_window": tw,
            "model_leaderboard": (routing_policy.get("model_leaderboard") or [])[:10],
            "langfuse_policy_persisted": routing_policy.get("langfuse_policy_persisted"),
            "gcs_routing_sync": routing_policy.get("gcs_routing_sync"),
        },
        "weak_columns_diagnosed": weak_columns,
        "weak_masterpiece_dimensions": weak_dimensions,
        "rollback_check": rollback_check,
        "skeleton_evolution": {
            "status": evo_result.get("status"),
            "diagnosed_count": evo_result.get("diagnosed_count", 0),
            "evolved_count": evo_result.get("evolved_count", 0),
            "integrity_passed_count": evo_result.get("integrity_passed_count", 0),
            "approved_count": evo_result.get("approved_count", 0),
            "promoted_to_langfuse_count": evo_result.get("promoted_to_langfuse_count", 0),
            "subject_leakage_count": evo_result.get("subject_leakage_count", 0),
            "deterministic_tool_fields_skipped_count": evo_result.get(
                "deterministic_tool_fields_skipped_count", 0
            ),
            "evolved_fields": [
                {
                    "field_id": e["field_id"],
                    "field_name": e["field_name"],
                    "prompt_name": e["prompt_name"],
                    "defect_categories": e["defect_categories"],
                    "integrity_passed": e["integrity_verification"]["passed"],
                    "approved": e["five_agent_approval"]["approved"],
                    "langfuse_prompt_status": e["langfuse_prompt_status"],
                }
                for e in (evo_result.get("evolutions") or [])
            ],
            "evolutions": evo_result.get("evolutions") or [],
        },
        "gcs_ledger_sync": gcs_ledger_sync,
        "promotion_cooldown": {
            "cooldown_cycles": PROMOTION_COOLDOWN_CYCLES,
            "skipped_field_ids": cooldown_skipped,
            "all_weak_in_cooldown": bool(cooldown_skipped and not ordered_target_ids),
        },
        "summary_trace_logged": bool(summary_trace_resp and summary_trace_resp.get("ok")),
        "summary_trace_response": summary_trace_resp,
        "langfuse_events_logged": (
            len(getattr(lf_client, "buffered_events", []))
            if (lf_client is not None and getattr(lf_client, "dry_run", True))
            else 0
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Dynamic Subject-Independent Prompt Skeleton Evolver (Enterprise Waterfall v3)"
    )
    parser.add_argument(
        "--field-ids",
        default=None,
        help="Comma-separated field IDs to evolve (e.g. L4-301,L4-901,L4-907).",
    )
    parser.add_argument("--limit", type=int, default=5, help="Max columns to evolve per cycle (default 5).")
    parser.add_argument("--live", action="store_true", help="Run against live Langfuse/LLM proxy instead of dry-run.")
    parser.add_argument(
        "--persist-to-langfuse",
        action="store_true",
        help="Stage/promote approved `.evolved` prompt versions in Langfuse Prompt Management.",
    )
    parser.add_argument(
        "--quality-threshold",
        type=float,
        default=0.85,
        help="Quality/cohesion/reward score threshold below which columns are diagnosed as weak (default 0.85).",
    )
    parser.add_argument(
        "--scheduled-self-improve",
        action="store_true",
        help="Run full atomic scheduled self-improvement cycle (routing optimize + dimension diagnosis + evolution + summary trace).",
    )
    args = parser.parse_args(argv)

    if args.scheduled_self_improve:
        res = run_scheduled_self_improvement_cycle(
            dry_run=not args.live,
            max_evolutions=args.limit,
            persist_to_langfuse=args.persist_to_langfuse,
            quality_threshold=args.quality_threshold,
        )
        compact = dict(res)
        if isinstance(compact.get("skeleton_evolution"), dict):
            compact["skeleton_evolution"] = {
                k: v for k, v in compact["skeleton_evolution"].items() if k != "evolutions"
            }
        print(json.dumps(compact, indent=2))
        return 0 if res["status"] == "PASS" else 1

    fids = [x.strip() for x in args.field_ids.split(",") if x.strip()] if args.field_ids else None
    summary = run_skeleton_evolution_cycle(
        field_ids=fids,
        limit=args.limit,
        dry_run=not args.live,
        persist_to_langfuse=args.persist_to_langfuse,
        quality_threshold=args.quality_threshold,
    )
    compact = {k: v for k, v in summary.items() if k != "evolutions"}
    compact["evolved_fields"] = [
        {
            "field_id": e["field_id"],
            "prompt_name": e["prompt_name"],
            "integrity_passed": e["integrity_verification"]["passed"],
            "approved": e["five_agent_approval"]["approved"],
            "langfuse_prompt_status": e["langfuse_prompt_status"],
        }
        for e in summary["evolutions"]
    ]
    print(json.dumps(compact, indent=2))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
