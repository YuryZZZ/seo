#!/usr/bin/env python3
"""
Builds the Enterprise Waterfall v3.0 Clean-Slate 60-Column Field Library,
4 Subject-Independent Content-Type Templates, Validation Rules Registry,
External Capability-Tier Model Routing Config, Thin 7-Stage Orchestrator Spec,
and Excel/CSV Master Intake Templates.

Reads the legacy 192-field library (read-only, untouched), retires all 176
legacy v1 split-brain/local-service fields (`is_active: false` with explicit
`deprecation_note` and `replaced_by`), and emits EXACTLY 60 active v3 columns
(`236` total fields: `60` active, `176` retired) into:
  data/imports/enterprise_v2/
    - field_library_v2.json
    - content_type_templates_v2.json
    - validation_rules_registry_v2.json
    - model_routing_config_v2.json
    - thin_7stage_orchestrator_spec.json
    - excel_intake_template_spec_v2.json
    - waterfall_v2_excel_master_template.csv
    - integrity_report_v2.json

Zero external dependencies (Python 3.12 stdlib only).
Zero hardcoded model IDs inside column definitions or council presets.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import re
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
REPO_ROOT = ROOT.parents[1]
SOURCE_LIBRARY = ROOT / "data" / "imports" / "complete_waterfall_field_library.json"
OUT_DIR = ROOT / "data" / "imports" / "enterprise_v2"
CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import contract_runtime_enforcer as enforcer  # noqa: E402

_CONTRACT_BRIEF_ROOTS = ("research_brief", "user_input")
_CONTRACT_TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")

ALL_CONTENT_TYPES: list[str] = [
    "landing_page_sales",
    "main_service_page",
    "informational_blog",
    "technical_deep_dive",
]
COMMERCIAL_CONTENT_TYPES: list[str] = [
    "landing_page_sales",
    "main_service_page",
]

DRAFT_2020_12_META_SCHEMA = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID_BASE = "https://waterfall-content-os.internal/schemas/v4.8"

DEFAULT_JSON_SCHEMA: dict[str, Any] = {
    "$schema": DRAFT_2020_12_META_SCHEMA,
    "type": "object",
    "additionalProperties": True,
    "minProperties": 1,
    "required": ["summary", "items"],
    "properties": {
        "summary": {"type": "string", "description": "Concise 1-sentence summary of the generated structured artifact."},
        "items": {"type": "array", "description": "Ordered structured entries produced for this column."},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1, "description": "Confidence score in [0, 1]."},
    },
}


def _draft2020_object_schema(
    field_id: str,
    field_name: str,
    title: str,
    description: str,
    required: list[str],
    properties: dict[str, Any],
) -> dict[str, Any]:
    if not required:
        raise ValueError(f"Active JSON column {field_id} ({field_name}) must declare non-empty 'required' list")
    return {
        "$schema": DRAFT_2020_12_META_SCHEMA,
        "$id": f"{SCHEMA_ID_BASE}/{field_id}/{field_name}.schema.json",
        "title": title,
        "description": description,
        "type": "object",
        "additionalProperties": True,
        "required": list(required),
        "properties": properties,
    }


def _draft2020_scalar_schema(
    field_id: str,
    field_name: str,
    title: str,
    description: str,
    output_type: str,
) -> dict[str, Any]:
    media_type = (
        "text/markdown"
        if output_type == "markdown"
        else ("application/ssml+xml" if field_id == "L5-910" else "text/plain")
    )
    schema: dict[str, Any] = {
        "$schema": DRAFT_2020_12_META_SCHEMA,
        "$id": f"{SCHEMA_ID_BASE}/{field_id}/{field_name}.schema.json",
        "title": title,
        "description": description,
        "type": "string",
        "minLength": 1,
        "contentMediaType": media_type,
    }
    if field_id == "L1-901":
        schema["enum"] = list(ALL_CONTENT_TYPES)
    elif field_id == "L1-007":
        schema["format"] = "uri"
    elif field_id == "L4-301":
        schema["maxLength"] = 60
    elif field_id == "L4-302":
        schema["maxLength"] = 160
    elif field_id == "L4-303":
        schema["pattern"] = "^[a-z0-9]+(?:-[a-z0-9]+)*$"
        schema["maxLength"] = 120
    elif field_id in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905"):
        schema["minLength"] = 2500
    elif field_id == "L4-906":
        schema["minLength"] = 1200
    elif field_id == "L5-910":
        schema["minLength"] = 120
    return schema


# Rich column-specific Draft 2020-12 JSON schemas for all 45 active JSON columns
# (ensuring ZERO active JSON columns fall back to generic empty-required stubs).
_COMMON_SUMMARY_PROP: dict[str, Any] = {"type": "string", "description": "Concise summary of this column output."}
_COMMON_CONFIDENCE_PROP: dict[str, Any] = {"type": "number", "minimum": 0, "maximum": 1, "description": "Confidence score in [0, 1]."}
_COMMON_TOOL_PROP: dict[str, Any] = {"type": "string", "description": "Deterministic Python stdlib tool identifier."}

COLUMN_SPECIFIC_JSON_SCHEMAS: dict[str, tuple[list[str], dict[str, Any]]] = {
    "L1-902": (
        ["summary", "items", "analysis_date", "has_ranking_update_overlap", "suppress_reactive_rewrites"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "description": "Matched Google rollout catalog entries overlapping the analysis window.", "items": {"type": "object", "properties": {"id": {"type": "string"}, "title": {"type": "string"}, "category": {"type": "string"}, "date_start": {"type": "string"}, "date_end": {"type": "string"}, "is_ranking_rollout": {"type": "boolean"}}}},
            "analysis_date": {"type": "string", "format": "date", "description": "ISO analysis date checked against updates_catalog.json."},
            "window_days": {"type": "integer", "minimum": 0, "description": "Overlap padding window in days."},
            "has_ranking_update_overlap": {"type": "boolean", "description": "True if date overlaps a Google Core/Spam/Discover rollout."},
            "suppress_reactive_rewrites": {"type": "boolean", "description": "True when reactive decay rewrites must be suppressed."},
            "ranking_overlap_count": {"type": "integer", "minimum": 0, "description": "Count of overlapping ranking rollouts."},
            "all_overlap_count": {"type": "integer", "minimum": 0, "description": "Total overlapping catalog events."},
            "source": {"type": "string", "description": "Deterministic update catalog runner source path."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L2-102": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Entity relationships, competitor information-gain gaps, and proof opportunities.", "items": {"type": "object"}},
            "core_entities": {"type": "array", "items": {"type": "string"}, "description": "Primary domain entities to ground across the page."},
            "competitor_gaps": {"type": "array", "items": {"type": "string"}, "description": "Concrete non-commodity gaps missed by competing pages."},
            "proof_opportunities": {"type": "array", "items": {"type": "string"}, "description": "First-party proof assets or benchmarks to highlight."},
            "buyer_objections": {"type": "array", "items": {"type": "string"}, "description": "Primary reader/buyer doubts to address."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L2-901": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "GSC Generative AI query groups and link-bearing AI Overview/AI Mode visibility metrics.", "items": {"type": "object"}},
            "query_groups": {"type": "array", "items": {"type": "string"}, "description": "Link-bearing AI surface query clusters."},
            "ai_impression_share_posture": {"type": "string", "description": "Link-bearing AI impression share posture (excluding unlinked mentions)."},
            "ctr_risk_notes": {"type": "string", "description": "Commodity CTR absorption risk vs non-commodity opportunity."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L2-903": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Feb 2026 Discover Core Update alignment checks (anti-clickbait, locality, author authority).", "items": {"type": "object"}},
            "clickbait_risk": {"type": "string", "description": "Assessed clickbait risk level (low/medium/high)."},
            "regional_relevance": {"type": "string", "description": "Country/market alignment assessment."},
            "author_authority_angle": {"type": "string", "description": "Verifiable practitioner authorship posture."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L2-904": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Unblended device-segmented CRO baselines (desktop vs mobile vs top-quartile).", "items": {"type": "object"}},
            "desktop_cvr_benchmark_pct": {"type": "string", "description": "Independent desktop CVR target range (4.5%-5.0%)."},
            "mobile_cvr_benchmark_pct": {"type": "string", "description": "Independent mobile CVR target range (2.0%-2.5%)."},
            "top_quartile_cvr_pct": {"type": "string", "description": "Top-quartile commerce benchmark (2.9%-4.1%+)."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L3-901": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Ordered H1-H4 multipart outline sections mapping Parts 01-06 and word budgets.", "items": {"type": "object"}},
            "h1_title": {"type": "string", "description": "Planned non-clickbait H1 heading."},
            "target_word_count": {"type": "string", "description": "Target word-count range aligned to the archetype."},
            "fan_out_mapping": {"type": "array", "items": {"type": "object"}, "description": "Mapping of L2-902 sub-queries to Parts 01-06 and L4-907."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L3-902": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Per-part drafting blueprints (narrative goal, reader objection, proof element, visual cue, transition hook).", "items": {"type": "object"}},
            "transition_hooks": {"type": "array", "items": {"type": "string"}, "description": "Sequential bridges connecting Parts 01 through 06."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L4-909": (
        ["summary", "items", "single_sentence_section_ratio", "sentence_len_std_words", "total_words_audited", "passed", "execution_tool"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Deterministic prose rhythm audit metrics and pass/fail checks.", "items": {"type": "object"}},
            "single_sentence_section_ratio": {"type": "number", "minimum": 0, "maximum": 1, "description": "Fraction of sections containing <=1 sentence (must be <= 0.20)."},
            "sentence_len_std_words": {"type": "number", "minimum": 0, "description": "Sentence-length standard deviation in words (must be >= 4.0)."},
            "total_words_audited": {"type": "integer", "minimum": 0, "description": "Total words audited across Parts 01-06."},
            "passed": {"type": "boolean", "description": "True when all anti-chunking thresholds pass."},
            "execution_tool": _COMMON_TOOL_PROP,
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L4-911": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Agentic commerce feed items (Google UCP / Merchant Center / Shopify Catalog / Stripe ACP).", "items": {"type": "object"}},
            "min_product_image_px": {"type": "integer", "minimum": 500, "description": "Minimum image side length in pixels (>= 500)."},
            "width": {"type": "integer", "minimum": 500, "description": "Primary feed image width in pixels (>= 500)."},
            "height": {"type": "integer", "minimum": 500, "description": "Primary feed image height in pixels (>= 500)."},
            "handling_cutoff_time": {"type": "string", "description": "Order fulfillment cutoff time with explicit timezone."},
            "minimum_order_value": {"type": "string", "description": "Minimum order threshold if applicable."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-901": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Visual brand art direction tokens (palette hex, lighting, illustration style, lens language).", "items": {"type": "object"}},
            "palette_hex": {"type": "array", "items": {"type": "string"}, "description": "Locked hex color palette inherited across L5-902..L5-914."},
            "negative_prompt": {"type": "string", "description": "Global negative constraints excluding garbled text, watermarks, or artifacts."},
            "width": {"type": "integer", "minimum": 500, "description": "Default target asset width in px."},
            "height": {"type": "integer", "minimum": 500, "description": "Default target asset height in px."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-902": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Hero image prompt variants across 16:9, 1:1, and 4:5 aspect ratios.", "items": {"type": "object"}},
            "negative_prompt": {"type": "string", "description": "Explicit negative constraints for hero image generation."},
            "width": {"type": "integer", "minimum": 500, "description": "Hero image width (>= 500px floor, 1024+ target)."},
            "height": {"type": "integer", "minimum": 500, "description": "Hero image height (>= 500px floor, 1024+ target)."},
            "alt_text": {"type": "string", "description": "Descriptive accessible alt text."},
            "filename_slug": {"type": "string", "description": "SEO-clean image filename slug."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-903": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 5, "description": "4-6+ custom editorial illustration prompts mapped 1:1 to major parts.", "items": {"type": "object"}},
            "negative_prompt": {"type": "string", "description": "Global illustration negative prompt."},
            "width": {"type": "integer", "minimum": 500, "description": "Illustration width (>= 500px)."},
            "height": {"type": "integer", "minimum": 500, "description": "Illustration height (>= 500px)."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-904": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Infographic & data-visualization specs grounded in Part 04 data.", "items": {"type": "object"}},
            "negative_prompt": {"type": "string", "description": "Negative prompt preventing illegible labels or distorted chart geometry."},
            "width": {"type": "integer", "minimum": 500, "description": "Infographic width (>= 500px)."},
            "height": {"type": "integer", "minimum": 500, "description": "Infographic height (>= 500px)."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-905": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "4-shot 2026 CRO narrative gallery prompts (utility, scale, durability, craftsmanship/specs).", "items": {"type": "object"}},
            "negative_prompt": {"type": "string", "description": "Negative prompt for commercial gallery fidelity."},
            "width": {"type": "integer", "minimum": 500, "description": "Gallery image width (>= 500px floor)."},
            "height": {"type": "integer", "minimum": 500, "description": "Gallery image height (>= 500px floor)."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-906": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 5, "description": "5+ distinct non-clickbait thumbnail hook variants for YouTube, Discover, and social.", "items": {"type": "object"}},
            "negative_prompt": {"type": "string", "description": "Negative prompt preventing clickbait clutter or garbled text."},
            "width": {"type": "integer", "minimum": 500, "description": "Thumbnail width (>= 500px)."},
            "height": {"type": "integer", "minimum": 500, "description": "Thumbnail height (>= 500px)."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-907": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Video creative brief beats (3-second hook, retention structure, aspect ratios, CTA destination).", "items": {"type": "object"}},
            "target_runtime_sec": {"type": "integer", "minimum": 15, "description": "Target main video runtime in seconds."},
            "cta_destination": {"type": "string", "description": "Primary post-view CTA destination."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-908": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 5, "description": "Shot-by-shot storyboard scenes with start_sec, end_sec, framing, camera movement, kinetic text, and SFX cue.", "items": {"type": "object"}},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-909": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 5, "description": "Per-scene AI video generation prompts with motion vector, seed lock, duration (4/8/12s), fps, and negative prompt.", "items": {"type": "object"}},
            "negative_prompt": {"type": "string", "description": "Global video motion negative prompt."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-911": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Fish Audio TTS voice casting, scene emotional arc, and A/B alternate voice entries.", "items": {"type": "object"}},
            "provider": {"type": "string", "description": "TTS provider identifier (fish_audio)."},
            "tts_engine": {"type": "string", "description": "Primary Fish Audio TTS engine (s2.1-pro)."},
            "fallback_tts_engine": {"type": "string", "description": "Fallback Fish Audio expressive engine (drama-3)."},
            "reference_id": {"type": "string", "description": "Fish Audio voice reference slot."},
            "loudness_target_lufs": {"type": "number", "description": "Target loudness in LUFS (-14.0)."},
            "prosody_tags": {"type": "array", "items": {"type": "string"}, "description": "Inline Fish Audio prosody tags."},
            "parameters": {"type": "object", "description": "Fish Audio inference parameters (speed, temperature, top_p, volume)."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-912": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Music, SFX timestamp table, voiceover ducking (-18 to -12 dB), and -14 LUFS mix specs.", "items": {"type": "object"}},
            "loudness_target_lufs": {"type": "number", "description": "Master integrated loudness target (-14.0 LUFS)."},
            "voiceover_ducking_db": {"type": "number", "description": "Music bed ducking level under narration (-18 to -12 dB)."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-913": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Accessible SRT/VTT caption cues, timestamped chapters, and VideoObject metadata.", "items": {"type": "object"}},
            "video_object_json_ld": {"type": "object", "description": "Schema.org VideoObject metadata payload."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L5-914": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "3-5 vertical 9:16 short-form cutdown specs (30-60s) with hooks, captions, and CTAs.", "items": {"type": "object"}},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L6-901": (
        ["summary", "items", "ssr_token_coverage", "json_ld_graph_present", "ssr_html_bytes", "prose_unique_tokens", "html_unique_tokens", "execution_tool"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Deterministic SSR HTML parity checks.", "items": {"type": "object"}},
            "ssr_token_coverage": {"type": "number", "minimum": 0, "maximum": 1, "description": "Raw SSR HTML vs prose unique token coverage ratio (>= 0.90)."},
            "json_ld_graph_present": {"type": "boolean", "description": "True if linked JSON-LD @graph is present in SSR HTML."},
            "ssr_html_bytes": {"type": "integer", "minimum": 0, "description": "Compiled SSR HTML payload size in bytes."},
            "prose_unique_tokens": {"type": "integer", "minimum": 0, "description": "Unique lexical tokens in source prose."},
            "html_unique_tokens": {"type": "integer", "minimum": 0, "description": "Unique lexical tokens in raw SSR HTML."},
            "execution_tool": _COMMON_TOOL_PROP,
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L6-902": (
        ["summary", "items", "telemetry_status", "execution_tool"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Field CWV p75 checks or honest pre-publish static diagnostics.", "items": {"type": "object"}},
            "telemetry_status": {"type": "string", "enum": ["LIVE_FIELD_RUM", "PRE_PUBLISH_NO_FIELD_RUM", "PRE_PUBLISH_ESTIMATE", "AWAITING_FIELD_RUM"], "description": "Explicit live vs pre-publish CWV telemetry status."},
            "inp_p75_ms": {"type": "number", "minimum": 0, "description": "Field p75 INP in ms (present when LIVE_FIELD_RUM)."},
            "lcp_p75_ms": {"type": "number", "minimum": 0, "description": "Field p75 LCP in ms (present when LIVE_FIELD_RUM)."},
            "cls_p75": {"type": "number", "minimum": 0, "description": "Field p75 CLS score (present when LIVE_FIELD_RUM)."},
            "static_html_kb": {"type": "number", "minimum": 0, "description": "Pre-publish static SSR HTML payload size in KB."},
            "estimated_cls_risk": {"type": "string", "description": "Pre-publish static CLS risk tier."},
            "execution_tool": _COMMON_TOOL_PROP,
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L6-903": (
        ["summary", "items", "telemetry_status", "execution_tool"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Store Web Pixel reconciliation items or honest pre-publish readiness checks.", "items": {"type": "object"}},
            "telemetry_status": {"type": "string", "enum": ["LIVE_STORE_EVENTS", "PRE_PUBLISH_AWAITING_STORE_EVENTS", "AWAITING_STORE_EVENTS"], "description": "Explicit live vs pre-publish store event status."},
            "tracking_variance_pct": {"type": "number", "minimum": 0, "description": "Server vs pixel order variance percentage (present when LIVE_STORE_EVENTS; must be < 2.0%)."},
            "pixel_dedup_contract_ready": {"type": "boolean", "description": "True when Web Pixel deduplication contract is verified pre-publish."},
            "execution_tool": _COMMON_TOOL_PROP,
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L6-904": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "PMax & AI Max paid media governance directives.", "items": {"type": "object"}},
            "generate_image_extraction": {"type": "string", "description": "Explicit PMax GENERATE_IMAGE_EXTRACTION policy (OPTED_OUT recommended unless curated)."},
            "exclude_first_party_customers": {"type": "boolean", "description": "True for net-new customer acquisition campaigns."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L6-501": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Editorial, factual grounding, FAQ consistency, and compliance audit findings.", "items": {"type": "object"}},
            "factual_grounding_score": {"type": "number", "minimum": 0, "maximum": 1, "description": "Factual grounding score (>= 0.85 required)."},
            "contradictions_found": {"type": "integer", "minimum": 0, "description": "Count of contradictions between body parts and FAQs."},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L6-502": (
        ["summary", "items", "canonical_url", "content_type", "meta_title", "meta_description", "execution_tool"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Artifact readiness inventory for CMS publishing.", "items": {"type": "object"}},
            "canonical_url": {"type": "string", "description": "Resolved canonical URL combining site_base_url and canonical_url_slug."},
            "content_type": {"type": "string", "enum": list(ALL_CONTENT_TYPES), "description": "Canonical page archetype."},
            "meta_title": {"type": "string", "description": "SEO meta title from L4-301."},
            "meta_description": {"type": "string", "description": "SEO meta description from L4-302."},
            "ssr_token_coverage": {"type": ["number", "null"], "description": "SSR token parity ratio copied from L6-901."},
            "execution_tool": _COMMON_TOOL_PROP,
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L6-515": (
        ["summary", "items", "total_assets", "execution_tool"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "description": "Ordered multimodal render queue entries bound to render_tier and render_model.", "items": {"type": "object"}},
            "total_assets": {"type": "integer", "minimum": 0, "description": "Count of queued multimodal render assets."},
            "execution_tool": _COMMON_TOOL_PROP,
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L7-601": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Omnichannel repurposed distribution assets (newsletter, social carousels, executive summary, short-form hooks).", "items": {"type": "object"}},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L7-604": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Non-cannibalizing hub-and-spoke follow-up URLs with reciprocal link anchors.", "items": {"type": "object"}},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L7-608": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Update-window-safe freshness milestones and decay refresh triggers.", "items": {"type": "object"}},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
    "L7-612": (
        ["summary", "items"],
        {
            "summary": _COMMON_SUMMARY_PROP,
            "items": {"type": "array", "minItems": 1, "description": "Segmented A/B CRO and Langfuse prompt/routing experiment hypotheses.", "items": {"type": "object"}},
            "confidence": _COMMON_CONFIDENCE_PROP,
        },
    ),
}

# ---------------------------------------------------------------------------
# Single External Runtime Routing Config (concrete runtime models live ONLY here)
# ZERO paid Claude or ElevenLabs defaults; Fish Audio s2.1-pro / drama-3 on tts_tier.
# ---------------------------------------------------------------------------
_CANONICAL_TIERS: dict[str, dict[str, Any]] = {
    "reasoning_tier": {
        "primary": "glm-5.4",
        "fallback": "qwen3.8-max-token-plan",
        "modality": "text",
        "candidate_pool": ["glm-5.4", "qwen3.8-max-token-plan", "glm-5.3", "qwen3.6-plus-token-plan", "dola-seed-2.0-lite"],
        "purpose": "Strategy, Site-DNA inference, query fan-out, multipart outline architecture, creative briefs & storyboards",
        "temperature": 0.2,
        "max_tokens": 16384,
        "thinking": {"enabled": True, "budget_tokens": 8192, "reasoning_effort": "high"},
    },
    "writer_tier": {
        "primary": "glm-5.4",
        "fallback": "qwen3.8-max-token-plan",
        "modality": "text",
        "candidate_pool": ["glm-5.4", "qwen3.8-max-token-plan", "glm-5.3", "qwen3.6-plus-token-plan", "dola-seed-2.0-lite"],
        "purpose": "Long-form pro human prose (Parts 01-06), page-grounded FAQs, hero/offer stacks, SSML voiceover scripts",
        "temperature": 0.5,
        "max_tokens": 32768,
        "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"},
    },
    "extractor_tier": {
        "primary": "qwen3.8-flash-token-plan",
        "fallback": "dola-seed-2.0-lite",
        "modality": "text",
        "candidate_pool": ["qwen3.8-flash-token-plan", "dola-seed-2.0-lite", "qwen3.6-plus-token-plan", "glm-5.3-flash"],
        "purpose": "Structured extraction, metadata, internal linking, JSON-LD @graph, multimodal prompt expansion, governance",
        "temperature": 0.1,
        "max_tokens": 8192,
        "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "low"},
    },
    "judge_tier": {
        "primary": "glm-5.4",
        "fallback": "qwen3.8-max-token-plan",
        "modality": "text",
        "candidate_pool": ["glm-5.4", "qwen3.8-max-token-plan", "glm-5.3", "qwen3.8-flash-token-plan", "dola-seed-2.0-lite", "glm-5.3-flash"],
        "purpose": "Automated factual, editorial quality, Discover anti-clickbait, and compliance judging",
        "temperature": 0.0,
        "max_tokens": 8192,
        "thinking": {"enabled": True, "budget_tokens": 2048, "reasoning_effort": "medium"},
    },
    "deterministic_tool_tier": {
        "primary": "python_stdlib_tool",
        "fallback": "python_stdlib_tool",
        "modality": "deterministic_tool",
        "candidate_pool": ["python_stdlib_tool"],
        "purpose": "Zero-LLM deterministic stdlib Python execution: intake normalization, update-window tagging, prose rhythm, SSR/CWV/Pixel audits, manifest assembly",
        "temperature": 0.0,
        "max_tokens": 0,
        "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"},
    },
    "image_render_tier": {
        "prompt_tier": "extractor_tier",
        "primary": "qwen3.8-flash-token-plan",
        "fallback": "dola-seed-2.0-lite",
        "modality": "image",
        "candidate_pool": ["qwen3.8-flash-token-plan", "dola-seed-2.0-lite", "qwen3.6-plus-token-plan", "glm-5.3-flash"],
        "render_model": "wan2.7-image-pro",
        "fallback_render_model": "qwen-image-3.0-pro",
        "render_model_candidates": ["wan2.7-image-pro", "qwen-image-3.0-pro", "wan2.7-image", "z-image-turbo"],
        "purpose": "Photorealistic hero images, editorial illustrations, infographics, PDP narrative galleries, social thumbnails",
        "temperature": 0.65,
        "max_tokens": 4096,
        "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"},
        "min_resolution": "1024x1024",
        "floor_resolution": "500x500",
    },
    "video_render_tier": {
        "prompt_tier": "extractor_tier",
        "primary": "qwen3.8-flash-token-plan",
        "fallback": "dola-seed-2.0-lite",
        "modality": "video",
        "candidate_pool": ["qwen3.8-flash-token-plan", "dola-seed-2.0-lite", "qwen3.6-plus-token-plan", "glm-5.3-flash"],
        "render_model": "wan3.0-video",
        "fallback_render_model": "happyhorse-1.1-i2v",
        "render_model_candidates": ["wan3.0-video", "happyhorse-1.1-i2v", "happyhorse-1.1-r2v", "happyhorse-1.1-t2v"],
        "purpose": "Explainer videos, VSL scenes, walkthrough demos, 9:16 short-form cutdowns",
        "temperature": 0.6,
        "max_tokens": 4096,
        "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"},
        "default_resolution": "1080p",
    },
    "tts_tier": {
        "prompt_tier": "extractor_tier",
        "primary": "qwen3.8-flash-token-plan",
        "fallback": "dola-seed-2.0-lite",
        "modality": "audio",
        "provider": "fish_audio",
        "candidate_pool": ["qwen3.8-flash-token-plan", "dola-seed-2.0-lite", "qwen3.6-plus-token-plan", "glm-5.3-flash"],
        "render_model": "s2.1-pro",
        "render_model_id": "fish-audio-s2.1-pro",
        "fallback_render_model": "drama-3",
        "fallback_render_model_id": "fish-audio-drama-3",
        "render_model_candidates": ["s2.1-pro", "drama-3", "qwen-audio-3.0-tts-plus", "qwen3-tts-flash"],
        "purpose": "Fish Audio human-natural TTS voiceovers with SSML pauses, prosody controls, and -14 LUFS mastering",
        "temperature": 0.4,
        "max_tokens": 4096,
        "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"},
        "loudness_target_lufs": -14.0,
    },
}

TIER_ALIASES: dict[str, str] = {
    "frontier_reasoning": "reasoning_tier",
    "frontier_writer": "writer_tier",
    "fast_extractor": "extractor_tier",
    "validator_judge": "judge_tier",
    "media_image_pro": "image_render_tier",
    "media_video_pro": "video_render_tier",
    "voice_tts_pro": "tts_tier",
}

# Council presets bind strictly to abstract capability_tier (ZERO concrete model_id strings!)
COUNCIL_MIX_PRESETS: dict[str, dict[str, Any]] = {
    "mix_reasoning_writer_judge": {
        "description": "Escalation-only 3-role council (architect + master writer + compliance judge) bound strictly to abstract capability tiers",
        "protocol": ["independent_draft", "cross_critique", "synthesis_and_score"],
        "rounds": 2,
        "participants": [
            {"role": "lead_architect", "capability_tier": "reasoning_tier", "temperature": 0.2, "thinking": {"enabled": True, "budget_tokens": 8192, "reasoning_effort": "high"}},
            {"role": "master_writer", "capability_tier": "writer_tier", "temperature": 0.5, "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"}},
            {"role": "compliance_judge", "capability_tier": "judge_tier", "temperature": 0.0, "thinking": {"enabled": True, "budget_tokens": 2048, "reasoning_effort": "medium"}},
        ],
        "synthesis_tier": "reasoning_tier",
        "langfuse_parent_span": "council_deliberation",
    },
    "mix_persuasion_cro_heavy": {
        "description": "Escalation-only CRO council for high-converting heroes, offer stacks, sales copy, and page-grounded FAQs",
        "protocol": ["independent_draft", "cross_critique", "synthesis_and_score"],
        "rounds": 2,
        "participants": [
            {"role": "cro_copy_lead", "capability_tier": "writer_tier", "temperature": 0.5, "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"}},
            {"role": "value_architect", "capability_tier": "reasoning_tier", "temperature": 0.25, "thinking": {"enabled": True, "budget_tokens": 8192, "reasoning_effort": "high"}},
            {"role": "anti_slop_editor", "capability_tier": "judge_tier", "temperature": 0.0, "thinking": {"enabled": True, "budget_tokens": 2048, "reasoning_effort": "medium"}},
        ],
        "synthesis_tier": "reasoning_tier",
        "langfuse_parent_span": "council_deliberation",
    },
    "mix_visual_cinema_director": {
        "description": "Escalation-only multimodal council for style-locked art direction, storyboards, and SSML voiceover cohesion",
        "protocol": ["independent_draft", "cross_critique", "synthesis_and_score"],
        "rounds": 2,
        "participants": [
            {"role": "brand_art_director", "capability_tier": "reasoning_tier", "temperature": 0.3, "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "high"}},
            {"role": "visual_prompt_stylist", "capability_tier": "writer_tier", "temperature": 0.55, "thinking": {"enabled": True, "budget_tokens": 4096, "reasoning_effort": "medium"}},
            {"role": "style_lock_auditor", "capability_tier": "judge_tier", "temperature": 0.0, "thinking": {"enabled": True, "budget_tokens": 2048, "reasoning_effort": "medium"}},
        ],
        "synthesis_tier": "reasoning_tier",
        "langfuse_parent_span": "council_deliberation",
    },
    "mix_fast_dual_vendor": {
        "description": "Low-latency 2-tier cross-check council for escalated structured/schema validation steps",
        "protocol": ["independent_draft", "cross_critique", "synthesis_and_score"],
        "rounds": 1,
        "participants": [
            {"role": "primary_drafter", "capability_tier": "writer_tier", "temperature": 0.3, "thinking": {"enabled": True, "budget_tokens": 2048, "reasoning_effort": "medium"}},
            {"role": "schema_challenger", "capability_tier": "extractor_tier", "temperature": 0.1, "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "low"}},
        ],
        "synthesis_tier": "judge_tier",
        "langfuse_parent_span": "council_deliberation",
    },
}

MODEL_ROUTING_CONFIG: dict[str, Any] = {
    "version": "2026.12",
    "architecture_version": "4.8",
    "providers": {
        "qwen_token_plan": {
            "display_name": "Alibaba Qwen Token-Plan via stateless-llm-proxy",
            "models": [
                "qwen3.8-flash-token-plan",
                "qwen3.8-max-token-plan",
                "qwen3.6-plus-token-plan",
            ],
        },
        "zhipu": {
            "display_name": "Zhipu GLM via stateless-llm-proxy",
            "models": ["glm-5.4", "glm-5.3", "glm-5.3-flash"],
        },
        "bytedance": {
            "display_name": "ByteDance Seed via stateless-llm-proxy",
            "models": ["dola-seed-2.0-lite"],
        },
        "fish_audio": {
            "display_name": "Fish Audio TTS",
            "models": ["s2.1-pro", "drama-3"],
        },
        "alibaba": {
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
        },
        "happyhorse": {
            "display_name": "HappyHorse video generation",
            "models": ["happyhorse-1.1-i2v", "happyhorse-1.1-r2v", "happyhorse-1.1-t2v"],
        },
        "local_stdlib": {
            "display_name": "Local Python Stdlib Deterministic Tool",
            "models": ["python_stdlib_tool"],
        },
    },
    "adaptive_langfuse_optimizer": {
        "enabled": True,
        "policy_prompt_name": "waterfall_v2.routing_policy.active",
        "ucb_exploration_c": 0.18,
        "min_samples_for_override": 2,
        "escalate_to_council_below_pass_rate": 0.85,
        "escalate_to_council_above_repair_rate": 0.25,
    },
    "tier_aliases": dict(TIER_ALIASES),
    "council_mix_presets": COUNCIL_MIX_PRESETS,
    "tiers": _CANONICAL_TIERS,
    "aliases": {
        name: {"$ref": f"#/external_runtime_routing_config/tiers/{name}"}
        for name in _CANONICAL_TIERS
    },
}

# ---------------------------------------------------------------------------
# Validation Rules Registry (27 rules; val_intent_enum fixed to json_enum!)
# ---------------------------------------------------------------------------
VALIDATION_RULES: list[dict[str, Any]] = [
    {"rule_id": "VAL_NON_EMPTY", "rule_name": "Non-empty output", "rule_type": "word_count_min", "rule_config_json": {"min_words": 1}, "severity": "error"},
    {"rule_id": "HF_NO_EMPTY_OUTPUT", "rule_name": "Hard-fail empty output", "rule_type": "word_count_min", "rule_config_json": {"min_words": 1}, "severity": "hard_fail"},
    {"rule_id": "VAL_JSON_VALID", "rule_name": "Valid JSON structure", "rule_type": "json_valid", "rule_config_json": {}, "severity": "error"},
    {"rule_id": "HF_JSON_SCHEMA_STRICT", "rule_name": "Hard-fail invalid JSON", "rule_type": "json_valid", "rule_config_json": {"strict_schema": True}, "severity": "hard_fail"},
    {"rule_id": "VAL_LIST_MIN_1", "rule_name": "List has >= 1 item", "rule_type": "list_min_len", "rule_config_json": {"min_len": 1}, "severity": "error", "is_active": False, "inactive_reason": "No active column references this rule."},
    {"rule_id": "VAL_LIST_MIN_5", "rule_name": "List has >= 5 items", "rule_type": "list_min_len", "rule_config_json": {"min_len": 5}, "severity": "error"},
    {"rule_id": "VAL_LIST_RANGE_10_15", "rule_name": "List has 10 to 15 items", "rule_type": "list_len_range", "rule_config_json": {"min_len": 10, "max_len": 15}, "severity": "error"},
    {"rule_id": "VAL_LONGFORM_PART_MIN", "rule_name": "Long-form part >= 550 words", "rule_type": "word_count_min", "rule_config_json": {"min_words": 550}, "severity": "error"},
    {"rule_id": "HF_ANTI_AI_SLOP", "rule_name": "Hard-fail banned AI slop clichés", "rule_type": "forbidden_terms_absent", "rule_config_json": {"terms": ["delve into", "in today's fast-paced digital landscape", "game-changer", "unlock the power of", "tapestry", "nestled"]}, "severity": "hard_fail"},
    {"rule_id": "VAL_ANTI_CHUNKING", "rule_name": "Single-sentence section ratio <= 0.20", "rule_type": "custom", "rule_config_json": {"max_single_sentence_section_ratio": 0.20, "min_sentence_len_std_words": 4}, "severity": "error"},
    {"rule_id": "HF_NO_RETIRED_SCHEMA", "rule_name": "Hard-fail retired FAQPage/HowTo organic markup", "rule_type": "forbidden_terms_absent", "rule_config_json": {"terms": ["\"@type\":\"FAQPage\"", "\"@type\": \"FAQPage\"", "\"@type\":\"HowTo\"", "\"@type\": \"HowTo\""]}, "severity": "hard_fail"},
    {"rule_id": "VAL_FAN_OUT_80", "rule_name": "Query fan-out coverage >= 0.80 (>=5 sub-queries)", "rule_type": "custom", "rule_config_json": {"min_subqueries": 5, "min_coverage": 0.80}, "severity": "error"},
    {"rule_id": "VAL_IMAGE_500_FLOOR", "rule_name": "Product/hero image >= 500x500px", "rule_type": "custom", "rule_config_json": {"min_side_px": 500, "min_area_px2": 250000}, "severity": "error"},
    {"rule_id": "HF_IMAGE_NEGATIVE_PROMPT", "rule_name": "Image prompt must specify negative constraints", "rule_type": "required_contains", "rule_config_json": {"contains_any": ["negative", "exclude", "avoid", "no text"]}, "severity": "hard_fail"},
    {"rule_id": "VAL_SSML_VOICE_READY", "rule_name": "Voice script contains pacing/pause markers", "rule_type": "required_contains", "rule_config_json": {"contains_any": ["<break", "[pause]", "WPM", "tone"]}, "severity": "error"},
    {"rule_id": "VAL_SSR_PARITY_90", "rule_name": "SSR raw HTML token coverage >= 0.90", "rule_type": "custom", "rule_config_json": {"min_token_coverage": 0.90}, "severity": "error"},
    {"rule_id": "VAL_CWV_P75", "rule_name": "CWV p75 INP<=200ms, LCP<=2500ms, CLS<=0.10 or honest pre-publish status", "rule_type": "custom", "rule_config_json": {"inp_ms_max": 200, "lcp_ms_max": 2500, "cls_max": 0.10, "allow_pre_publish_status": "PRE_PUBLISH_NO_FIELD_RUM"}, "severity": "error"},
    {"rule_id": "VAL_FACT_JUDGE", "rule_name": "LLM judge factual grounding", "rule_type": "llm_judge_factual", "rule_config_json": {"min_score": 0.85}, "severity": "error"},
    {"rule_id": "HF_TRACKING_VARIANCE", "rule_name": "Hard-fail Web Pixel variance >= 2% (allows honest pre-publish status)", "rule_type": "custom", "rule_config_json": {"max_variance_pct": 2.0, "allow_pre_publish_status": "PRE_PUBLISH_AWAITING_STORE_EVENTS"}, "severity": "hard_fail"},
    # Compatibility rules (including fixed json_enum for L2-101)
    {"rule_id": "val_json", "rule_name": "Valid JSON check", "rule_type": "json_valid", "rule_config_json": {}, "severity": "error", "is_active": False, "inactive_reason": "No active column references this rule."},
    {"rule_id": "val_list_min_3", "rule_name": "List has >= 3 items", "rule_type": "list_min_len", "rule_config_json": {"min_len": 3}, "severity": "error", "is_active": False, "inactive_reason": "No active column references this rule."},
    {"rule_id": "val_non_empty", "rule_name": "Non-empty output", "rule_type": "word_count_min", "rule_config_json": {"min_words": 1}, "severity": "error", "is_active": False, "inactive_reason": "No active column references this rule."},
    {"rule_id": "val_html_valid", "rule_name": "Valid HTML fragment", "rule_type": "custom", "rule_config_json": {"check": "html_well_formed"}, "severity": "error", "is_active": False, "inactive_reason": "No active column references this rule."},
    {"rule_id": "val_intent_enum", "rule_name": "Search intent JSON enum", "rule_type": "json_enum", "rule_config_json": {"json_key": "intent", "allowed": ["informational", "commercial", "transactional", "navigational", "local"]}, "severity": "error"},
    {"rule_id": "val_max_chars_60", "rule_name": "SEO title <= 60 chars", "rule_type": "max_length", "rule_config_json": {"max_chars": 60}, "severity": "error"},
    {"rule_id": "val_max_chars_160", "rule_name": "Meta description <= 160 chars", "rule_type": "max_length", "rule_config_json": {"max_chars": 160}, "severity": "error"},
    {"rule_id": "val_min_3000", "rule_name": "Long-form >= 3000 words", "rule_type": "word_count_min", "rule_config_json": {"min_words": 3000}, "severity": "error", "is_active": False, "inactive_reason": "No active column references this rule."},
    {"rule_id": "val_slug_pattern", "rule_name": "URL slug pattern", "rule_type": "regex_match", "rule_config_json": {"pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"}, "severity": "error"},
]


# ---------------------------------------------------------------------------
# Field builder (ZERO concrete model_id strings!)
# ---------------------------------------------------------------------------
def make_v3_field(
    field_id: str,
    field_name: str,
    section: str,
    field_mode: str,
    waterfall_level: int,
    depends_on: list[str],
    output_type: str,
    objective: str,
    dp_template: str,
    capability_tier: str,
    val_rules: list[str],
    hf_rules: list[str],
    *,
    render_tier: str | None = None,
    execution_policy: str = "run_once",
    escalation_eligible: bool = False,
    council_preset: str = "mix_reasoning_writer_judge",
    must_do: list[str] | None = None,
    must_not_do: list[str] | None = None,
    json_schema: dict[str, Any] | None = None,
    content_types: list[str] | None = None,
) -> dict[str, Any]:
    if capability_tier not in _CANONICAL_TIERS:
        raise ValueError(f"Unknown capability_tier '{capability_tier}' on {field_id}")
    if render_tier is not None and render_tier not in _CANONICAL_TIERS:
        raise ValueError(f"Unknown render_tier '{render_tier}' on {field_id}")
    if council_preset not in COUNCIL_MIX_PRESETS:
        raise ValueError(f"Unknown council_preset '{council_preset}' on {field_id}")

    tier_cfg = _CANONICAL_TIERS[capability_tier]
    human_title = f"{field_id} — {field_name.replace('_', ' ').title()}"
    if output_type == "json":
        if json_schema is not None:
            req = list(json_schema.get("required") or [])
            props = dict(json_schema.get("properties") or {})
            resolved_json_schema: dict[str, Any] | None = _draft2020_object_schema(
                field_id=field_id,
                field_name=field_name,
                title=human_title,
                description=objective,
                required=req,
                properties=props,
            )
        elif field_id in COLUMN_SPECIFIC_JSON_SCHEMAS:
            req, props = COLUMN_SPECIFIC_JSON_SCHEMAS[field_id]
            resolved_json_schema = _draft2020_object_schema(
                field_id=field_id,
                field_name=field_name,
                title=human_title,
                description=objective,
                required=req,
                properties=props,
            )
        else:
            raise ValueError(
                f"Active JSON column {field_id} ({field_name}) must define an explicit column-specific json_schema"
            )
        resolved_value_schema: dict[str, Any] = dict(resolved_json_schema)
    else:
        resolved_json_schema = None
        resolved_value_schema = _draft2020_scalar_schema(
            field_id=field_id,
            field_name=field_name,
            title=human_title,
            description=objective,
            output_type=output_type,
        )

    obs_type = "span" if capability_tier == "deterministic_tool_tier" else "generation"
    tags = [
        f"level:L{waterfall_level}",
        f"section:{section}",
        f"mode:{field_mode}",
        f"tier:{capability_tier}",
    ]
    if render_tier:
        tags.append(f"render_tier:{render_tier}")

    return {
        "field_id": field_id,
        "field_name": field_name,
        "section": section,
        "field_mode": field_mode,
        "waterfall_level": waterfall_level,
        "depends_on": list(depends_on),
        "execution_policy": execution_policy,
        "content_types": list(content_types or ALL_CONTENT_TYPES),
        "system_instruction": {
            "objective": objective,
            "must_do": list(
                must_do
                or [
                    "Ground every claim in verified facts, first-party data, or explicit user inputs.",
                    "Write natural, authoritative human prose suited to the target content archetype and inferred vertical.",
                ]
            ),
            "must_not_do": list(
                must_not_do
                or [
                    "Do not produce AI slop clichés, filler intros, or bot-only artificial chunking.",
                    "Do not invent statistics, case studies, credentials, APIs, or URLs.",
                ]
            ),
        },
        "dynamic_prompt": dp_template,
        "execution_config": {
            "capability_tier": capability_tier,
            "render_tier": render_tier,
            "temperature": tier_cfg.get("temperature", 0.2),
            "max_tokens": tier_cfg.get("max_tokens", 8192),
            "thinking": dict(tier_cfg["thinking"]),
            "langfuse": {
                "enabled": True,
                "trace_name": None if capability_tier == "deterministic_tool_tier" else f"waterfall_v2.L{waterfall_level}.{field_id}",
                "langfuse_prompt_name": None if capability_tier == "deterministic_tool_tier" else f"waterfall_v2.{field_id}.{field_name}",
                "approval_flow_trace_name": None if capability_tier == "deterministic_tool_tier" else f"prompt_approval.L{waterfall_level}.{field_id}",
                "observation_type": obs_type,
                "tags": tags,
                "score_on_validation": True,
            },
            "council_deliberation": {
                "enabled": False,
                "trigger_mode": "escalation_only",
                "escalation_eligible": bool(escalation_eligible),
                "council_preset": council_preset,
            },
        },
        "validation_rule_ids": list(val_rules),
        "hard_fail_rule_ids": list(hf_rules),
        "output_type": output_type,
        "json_schema": resolved_json_schema,
        "value_json_schema": resolved_value_schema,
        "output_contract": {
            "output_type": output_type,
            "json_schema": resolved_json_schema,
            "value_json_schema": resolved_value_schema,
        },
        "is_active": True,
    }


# ---------------------------------------------------------------------------
# EXACT 60 Active v3.0 Columns (L1:10, L2:6, L3:5, L4:14, L5:14, L6:7, L7:4)
# ---------------------------------------------------------------------------
def build_active_v3_fields() -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []

    # =========================================================================
    # L1 (10 active): Intake, Update Window Tag, Site-DNA Adapter & Persona
    # =========================================================================
    fields.extend([
        make_v3_field(
            "L1-000", "excel_base_brief", "Inputs", "input", 1, [], "json",
            "Leftmost Column 1 (Excel base upload): accept either a single structured/freeform Excel cell containing overall site description, page type, main keyword, topics, target outcome, and market, OR the merged record of the first few Excel intake columns.",
            "Leftmost Excel Base Brief (Column A): {{excel_base_brief}}",
            "deterministic_tool_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            execution_policy="manual_override_allowed",
            json_schema={
                "type": "object",
                "required": ["overall_site_description", "content_type_profile", "main_keyword", "topics"],
                "additionalProperties": True,
                "properties": {
                    "overall_site_description": {"type": "string"},
                    "content_type_profile": {"type": "string"},
                    "main_keyword": {"type": "string"},
                    "topics": {"type": "array"},
                    "desired_outcome": {"type": "string"},
                    "target_market": {"type": "string"},
                    "intake_mode": {"type": "string"},
                },
            },
        ),
        make_v3_field(
            "L1-903", "overall_site_description", "Inputs", "input", 1, ["L1-000"], "string",
            "Subject-independent overall description of the website, brand, product/service offering, domain vertical, target audience, editorial voice, and authority posture.",
            "Overall site description (from Excel Column B or extracted from {{row.L1-000.excel_base_brief}}): {{overall_site_description}}",
            "deterministic_tool_tier", ["VAL_NON_EMPTY"], ["HF_NO_EMPTY_OUTPUT"],
            execution_policy="manual_override_allowed",
        ),
        make_v3_field(
            "L1-901", "content_type_profile", "Inputs", "input", 1, ["L1-000"], "string",
            "Select the canonical content archetype: landing_page_sales, main_service_page, informational_blog, or technical_deep_dive.",
            "Target content type profile (from Excel Column C or {{row.L1-000.excel_base_brief}}): {{content_type_profile}}",
            "deterministic_tool_tier", ["VAL_NON_EMPTY"], ["HF_NO_EMPTY_OUTPUT"],
            execution_policy="manual_override_allowed",
        ),
        make_v3_field(
            "L1-001", "keyword", "Core", "input", 1, ["L1-000"], "string",
            "Primary target search keyword for the target website, inferred domain vertical, and {{content_type_profile}} archetype.",
            "Primary target keyword (from Excel Column D or {{row.L1-000.excel_base_brief}}): {{keyword}}",
            "deterministic_tool_tier", ["VAL_NON_EMPTY"], ["HF_NO_EMPTY_OUTPUT"],
            execution_policy="manual_override_allowed",
        ),
        make_v3_field(
            "L1-904", "page_topics_and_outcome", "Inputs", "input", 1, ["L1-000"], "json",
            "Subject-independent topics, subtopics, desired reader/conversion outcome, and uploaded source notes for this page row.",
            "Page topics, subtopics, and desired outcome (from Excel Column E or {{row.L1-000.excel_base_brief}}): {{page_topics_and_outcome}}",
            "deterministic_tool_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            execution_policy="manual_override_allowed",
            json_schema={
                "type": "object",
                "required": ["primary_topic", "topics", "desired_outcome"],
                "additionalProperties": True,
                "properties": {
                    "primary_topic": {"type": "string"},
                    "topics": {"type": "array"},
                    "desired_outcome": {"type": "string"},
                    "source_notes": {"type": "string"},
                },
            },
        ),
        make_v3_field(
            "L1-002", "location", "GEO", "input", 1, ["L1-000"], "string",
            "Target geographic market, country, region, or Global scope for the target website and {{content_type_profile}} archetype.",
            "Target market or location (from Excel Column F or {{row.L1-000.excel_base_brief}}): {{location}}",
            "deterministic_tool_tier", ["VAL_NON_EMPTY"], ["HF_NO_EMPTY_OUTPUT"],
            execution_policy="manual_override_allowed",
        ),
        make_v3_field(
            "L1-007", "site_base_url", "Inputs", "input", 1, ["L1-000"], "string",
            "Canonical root domain / site base URL used for internal linking, JSON-LD @id URIs, and pre-publish telemetry checks.",
            "Canonical site base URL (from {{row.L1-000.excel_base_brief}} or explicit override): {{site_base_url}}",
            "deterministic_tool_tier", ["VAL_NON_EMPTY"], ["HF_NO_EMPTY_OUTPUT"],
            execution_policy="manual_override_allowed",
        ),
        make_v3_field(
            "L1-902", "google_update_window_tag", "Inputs", "deterministic_tool", 1, ["L1-000"], "json",
            "Deterministic tool: tag whether the current analysis/publish window overlaps a Dec 2025-Dec 2026 or Jan 2027 Google Core/Spam/Discover rollout via updates_catalog.json.",
            "Check {{analysis_date}} against docs/industry_updates_2025_2026/updates_catalog.json for row {{row.L1-000.excel_base_brief}}.",
            "deterministic_tool_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            execution_policy="run_once",
        ),
        make_v3_field(
            "L1-905", "dynamic_site_dna_and_prompt_adapter", "Inputs", "derived", 1,
            ["L1-000", "L1-001", "L1-002", "L1-901", "L1-903", "L1-904"],
            "json",
            "LLM AI Dynamic Prompt & System-Instruction Adapter: read the leftmost Excel base brief, overall site description, content type, main keyword, and topics, infer the exact domain vertical, regulated YMYL status, and audience register, and generate the adapted system-instruction directives, dynamic-prompt framing, compliance guardrails, and visual/media aesthetic seed injected into every downstream column skeleton.",
            "Read the leftmost Excel base brief and intake columns and synthesize the subject-specific Site-DNA & Prompt/System-Instruction Adaptation JSON that updates all downstream column skeletons:\n"
            "- Excel Base Brief: {{row.L1-000.excel_base_brief}}\n"
            "- Overall Site Description: {{row.L1-903.overall_site_description}}\n"
            "- Page Archetype: {{row.L1-901.content_type_profile}}\n"
            "- Main Keyword: {{row.L1-001.keyword}}\n"
            "- Topics & Desired Outcome: {{row.L1-904.page_topics_and_outcome}}\n"
            "- Target Market / Location: {{row.L1-002.location}}",
            "reasoning_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
            json_schema={
                "type": "object",
                "required": [
                    "inferred_subject_vertical",
                    "adapted_system_directive",
                    "adapted_prompt_framing",
                    "brand_voice_and_persona",
                    "compliance_guardrails",
                    "visual_style_seed",
                ],
                "additionalProperties": True,
                "properties": {
                    "inferred_subject_vertical": {"type": "string"},
                    "is_regulated_ymyl": {"type": "boolean"},
                    "adapted_system_directive": {"type": "string"},
                    "adapted_prompt_framing": {"type": "string"},
                    "brand_voice_and_persona": {"type": "string"},
                    "compliance_guardrails": {"type": "array"},
                    "visual_style_seed": {"type": "string"},
                },
            },
        ),
        make_v3_field(
            "L1-005", "audience_and_persona_profile", "Inputs", "derived", 1,
            ["L1-000", "L1-905"],
            "json",
            "Synthesize the structured buyer/reader audience profile, practitioner author persona, sophistication level, objections, and tone boundaries dynamically from L1-000 and L1-905 Site-DNA.",
            "Derive structured `audience_and_persona_profile` JSON (target audience segments, buying/research sophistication, practitioner author persona, voice guardrails) grounded in {{row.L1-000.excel_base_brief}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            json_schema={
                "type": "object",
                "required": ["primary_audience", "author_persona", "voice_register"],
                "additionalProperties": True,
                "properties": {
                    "primary_audience": {"type": "string"},
                    "author_persona": {"type": "string"},
                    "voice_register": {"type": "string"},
                    "key_pain_points": {"type": "array"},
                },
            },
        ),
    ])

    # =========================================================================
    # L2 (6 active): Search Intent, Entity/Gap Map, GSC GenAI, Fan-Out, Discover, CRO
    # =========================================================================
    fields.extend([
        make_v3_field(
            "L2-101", "search_intent", "Strategy", "derived", 2,
            ["L1-001", "L1-002", "L1-901", "L1-905"],
            "json",
            "Classify the primary search intent for the target keyword and market into one of the canonical values (`informational`, `commercial`, `transactional`, `navigational`, `local`) with concise domain-grounded rationale.",
            "Return JSON with `intent` (strictly one of: `informational`, `commercial`, `transactional`, `navigational`, `local`) and `rationale` for keyword {{row.L1-001.keyword}}, market {{row.L1-002.location}}, and archetype {{row.L1-901.content_type_profile}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "val_intent_enum"], ["HF_JSON_SCHEMA_STRICT"],
            json_schema={
                "type": "object",
                "required": ["intent", "rationale"],
                "additionalProperties": True,
                "properties": {
                    "intent": {
                        "type": "string",
                        "enum": ["informational", "commercial", "transactional", "navigational", "local"],
                    },
                    "rationale": {"type": "string"},
                },
            },
        ),
        make_v3_field(
            "L2-102", "entity_and_competitor_gap_map", "Strategy", "research", 2,
            ["L1-001", "L1-903", "L1-905"],
            "json",
            "Map core subject entities, entity relationships, competitor information-gain gaps, non-commodity proof opportunities, and buyer objections for this website and keyword.",
            "Build `entity_and_competitor_gap_map` JSON for {{row.L1-001.keyword}} and site {{row.L1-903.overall_site_description}} using Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L2-901", "gsc_genai_surface_metrics", "Strategy", "research", 2,
            ["L1-001", "L1-902", "L1-905"],
            "json",
            "Summarize GSC Generative AI surface visibility posture (link-bearing AI Overview/AI Mode query groups, CTR risk vs non-commodity opportunity) without counting unlinked mentions.",
            "Analyze GSC generativeAi surface posture for {{row.L1-001.keyword}} factoring in update window {{row.L1-902.google_update_window_tag}} and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L2-902", "query_fan_out_lattice", "Strategy", "research", 2,
            ["L1-001", "L1-901", "L1-905"],
            "json",
            "Map primary intent plus >=5 secondary/tertiary sub-queries that AI Overviews/AI Mode generate via query fan-out, ensuring >=85% planned coverage.",
            "Return STRICT JSON ONLY (no markdown prose outside JSON) with exact top-level keys:\n"
            "- `summary`: 1-sentence overview of the fan-out lattice\n"
            "- `sub_queries`: array of >=5 distinct, specific secondary/tertiary string sub-queries\n"
            "- `items`: array of >=5 objects (`{\"sub_query\": \"...\", \"priority\": 1, \"intent_angle\": \"...\", \"covered\": true}`)\n"
            "- `fan_out_coverage`: float >= 0.85 (e.g., 0.92, <= 1.0)\n"
            "- `confidence`: float 0..1\n"
            "Target keyword {{row.L1-001.keyword}} and content type {{row.L1-901.content_type_profile}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID", "VAL_FAN_OUT_80"], ["HF_JSON_SCHEMA_STRICT"],
            escalation_eligible=True,
            json_schema={
                "type": "object",
                "required": ["summary", "sub_queries", "items", "fan_out_coverage"],
                "additionalProperties": True,
                "properties": {
                    "summary": {"type": "string"},
                    "sub_queries": {"type": "array", "minItems": 5, "items": {"type": "string"}},
                    "items": {"type": "array", "minItems": 5},
                    "fan_out_coverage": {"type": "number", "minimum": 0.80, "maximum": 1.0},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        ),
        make_v3_field(
            "L2-903", "discover_local_anti_clickbait_check", "Strategy", "validation", 2,
            ["L1-001", "L1-002", "L1-905"],
            "json",
            "Verify Feb 2026 Discover Core Update alignment: country/market relevance, non-clickbait substantive framing, and verifiable author authority angle.",
            "Audit Discover readiness and anti-clickbait compliance for {{row.L1-001.keyword}} in {{row.L1-002.location}} under Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "judge_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L2-904", "device_segmented_cro_baseline", "Strategy", "research", 2,
            ["L1-901", "L1-905"],
            "json",
            "Record independent 2026 CVR benchmarks (desktop 4.5-5.0%, mobile 2.0-2.5%, top-quartile commerce 2.9-4.1%+) without blending devices.",
            "Set device-segmented CRO baseline and mobile-lift target for {{row.L1-901.content_type_profile}} grounded in {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            content_types=COMMERCIAL_CONTENT_TYPES,
        ),
    ])

    # =========================================================================
    # L3 (5 active): Outline, Part Plan, Internal Links, Hero, Offer Stack
    # =========================================================================
    fields.extend([
        make_v3_field(
            "L3-901", "master_outline_multipart", "Planning", "derived", 3,
            ["L1-901", "L1-905", "L2-102", "L2-902"],
            "json",
            "Architect a complete multipart outline (H1->H2->H3->H4) with word targets matched to the archetype (2,500-8,000 words), mapping every entity gap and fan-out sub-query across Parts 01-06.",
            "Build master multipart outline for {{row.L1-901.content_type_profile}} on {{keyword}} incorporating entity/gap map {{row.L2-102.entity_and_competitor_gap_map}} and fan-out lattice {{row.L2-902.query_fan_out_lattice}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            escalation_eligible=True,
        ),
        make_v3_field(
            "L3-902", "part_by_part_draft_plan", "Planning", "derived", 3,
            ["L1-905", "L3-901"],
            "json",
            "For each outline part (Parts 01-06) specify narrative goal, target reader objection, non-commodity proof element, data table/visual cue, and transition hook.",
            "Create part-by-part drafting blueprint from {{row.L3-901.master_outline_multipart}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L3-903", "internal_linking_graph_plan", "Planning", "derived", 3,
            ["L1-905", "L3-901"],
            "json",
            "Design hub-and-spoke internal linking map: top-level `items` array of >=5 objects, each containing `source_part`, descriptive `anchor_text`, resolvable `href` (relative `/slug` URL), and `intent_bridge`.",
            "Return STRICT JSON ONLY with exact top-level keys:\n"
            "- `summary`: 1-sentence hub-and-spoke linking overview\n"
            "- `items`: array of >=5 link objects, EACH containing exact keys `source_part` (e.g., \"Part 02\"), `anchor_text` (descriptive non-generic anchor), `href` (clean relative `/slug-path` URL), and `intent_bridge` (why the reader clicks)\n"
            "- `confidence`: float 0..1\n"
            "Build for outline {{row.L3-901.master_outline_multipart}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "VAL_LIST_MIN_5"], ["HF_JSON_SCHEMA_STRICT"],
            json_schema={
                "type": "object",
                "required": ["summary", "items"],
                "additionalProperties": True,
                "properties": {
                    "summary": {"type": "string"},
                    "items": {
                        "type": "array",
                        "minItems": 5,
                        "items": {
                            "type": "object",
                            "required": ["source_part", "anchor_text", "href"],
                            "properties": {
                                "source_part": {"type": "string"},
                                "anchor_text": {"type": "string"},
                                "href": {"type": "string"},
                                "intent_bridge": {"type": "string"},
                            },
                        },
                    },
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        ),
        make_v3_field(
            "L3-904", "three_second_confidence_hero", "Planning", "content", 3,
            ["L1-901", "L1-905", "L3-901"],
            "json",
            "Design above-the-fold hero passing the 3-second confidence rule: instant clarity, concrete benefit-first headline, verifiable trust proof, specific action+deliverable CTA, and objection-removing microcopy.",
            "Return STRICT JSON ONLY with exact top-level keys:\n"
            "- `summary`: concrete >=8-word buyer outcome + mechanism summary (zero throat-clearing fluff)\n"
            "- `headline`: crisp <=12-word benefit-first H1 outcome promise\n"
            "- `subheadline`: 1-2 sentences quantifying buyer outcome, timeframe, and how it works without friction\n"
            "- `primary_cta`: specific action verb + concrete deliverable/timeframe (e.g., \"Start Your 14-Day Sandbox Audit\", \"Schedule Your 45-Minute Diagnostic Quote\" — NEVER vague \"Learn More\" or \"Click Here\")\n"
            "- `secondary_cta`: low-friction concrete alternative CTA\n"
            "- `trust_proof`: verifiable SLA, guarantee, metric with units, or authority proof grounded in Site-DNA\n"
            "- `objection_microcopy`: concise 8-18 word risk-reversal line placed directly below primary_cta\n"
            "- `items`: array of >=3 hero slot objects (`{\"slot\": \"primary_outcome\"|\"trust_proof\"|\"primary_cta\"|\"risk_reversal\", \"copy\": \"...\"}`)\n"
            "- `confidence`: float 0..1\n"
            "Write for {{row.L1-901.content_type_profile}} targeting {{keyword}} using outline {{row.L3-901.master_outline_multipart}} and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
            council_preset="mix_persuasion_cro_heavy",
            content_types=COMMERCIAL_CONTENT_TYPES,
            json_schema={
                "type": "object",
                "required": ["summary", "headline", "subheadline", "primary_cta", "trust_proof", "items"],
                "additionalProperties": True,
                "properties": {
                    "summary": {"type": "string"},
                    "headline": {"type": "string"},
                    "subheadline": {"type": "string"},
                    "primary_cta": {"type": "string"},
                    "secondary_cta": {"type": "string"},
                    "trust_proof": {"type": "string"},
                    "objection_microcopy": {"type": "string"},
                    "items": {"type": "array", "minItems": 3},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        ),
        make_v3_field(
            "L3-905", "conversion_offer_stack", "Planning", "content", 3,
            ["L1-905", "L3-904"],
            "json",
            "Define full conversion offer stack: core deliverable, itemized value anchors, explicit written risk-reversal guarantee, timeline promise, transparent pricing framing, and specific CTA ladder.",
            "Return STRICT JSON ONLY with exact top-level keys:\n"
            "- `summary`: benefit-before-feature synthesis of why this offer eliminates buyer risk\n"
            "- `core_offer`: exact core deliverable, scope, and concrete buyer outcome\n"
            "- `value_anchors`: array of >=3 itemized included components/deliverables with clear buyer benefit\n"
            "- `risk_reversal_guarantee`: explicit written guarantee, trial/refund window, SLA credit, fixed-price protection, or cancel-anytime terms grounded in Site-DNA\n"
            "- `timeline_promise`: concrete onboarding/delivery timeframe with numeric units\n"
            "- `pricing_framing`: transparent pricing tiers or cost-driver logic with zero hidden fees\n"
            "- `cta_ladder`: array of specific primary/secondary action+deliverable CTAs (zero vague \"Learn More\")\n"
            "- `items`: array of >=3 structured offer-stack entries\n"
            "- `confidence`: float 0..1\n"
            "Extend hero {{row.L3-904.three_second_confidence_hero}} for {{content_type_profile}} in {{location}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
            council_preset="mix_persuasion_cro_heavy",
            content_types=COMMERCIAL_CONTENT_TYPES,
            json_schema={
                "type": "object",
                "required": ["summary", "risk_reversal_guarantee", "items"],
                "additionalProperties": True,
                "properties": {
                    "summary": {"type": "string"},
                    "core_offer": {"type": "string"},
                    "core_deliverable": {"type": "string"},
                    "value_anchors": {"type": "array", "minItems": 3},
                    "risk_reversal_guarantee": {"type": "string"},
                    "timeline_promise": {"type": "string"},
                    "pricing_framing": {"type": "string"},
                    "cta_ladder": {"type": "array"},
                    "items": {"type": "array", "minItems": 3},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        ),
    ])

    # =========================================================================
    # L4 (14 active): Meta/Slug, Parts 01-06, Grounded FAQs, Microcopy, Rhythm, Schema, Feed
    # =========================================================================
    fields.extend([
        make_v3_field(
            "L4-301", "seo_meta_title", "Publish", "content", 4,
            ["L1-001", "L1-905", "L3-901"],
            "string",
            "Write a Discover-safe, non-clickbait SEO meta title (<= 60 characters) incorporating the primary keyword naturally and aligned to the page archetype.",
            "Write concise `seo_meta_title` (<= 60 characters, zero clickbait) for {{row.L1-001.keyword}} matching outline {{row.L3-901.master_outline_multipart}} and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_NON_EMPTY", "val_max_chars_60"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
        ),
        make_v3_field(
            "L4-302", "seo_meta_description", "Publish", "content", 4,
            ["L1-001", "L1-905", "L3-901"],
            "string",
            "Write a crisp, conversion-aware SEO meta description (<= 160 characters) summarizing the concrete value delivered on the page.",
            "Write concise `seo_meta_description` (<= 160 characters) for {{row.L1-001.keyword}} summarizing {{row.L3-901.master_outline_multipart}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_NON_EMPTY", "val_max_chars_160"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
        ),
        make_v3_field(
            "L4-303", "canonical_url_slug", "Publish", "derived", 4,
            ["L1-001", "L1-901", "L1-905"],
            "string",
            "Generate a clean lowercase hyphenated canonical URL slug matching `^[a-z0-9]+(?:-[a-z0-9]+)*$`.",
            "Output ONLY a clean lowercase hyphenated URL slug (`^[a-z0-9]+(?:-[a-z0-9]+)*$`) for keyword {{row.L1-001.keyword}} and archetype {{row.L1-901.content_type_profile}}.",
            "extractor_tier", ["VAL_NON_EMPTY", "val_slug_pattern"], ["HF_NO_EMPTY_OUTPUT"],
        ),
        make_v3_field(
            "L4-901", "longform_part_01_intro_bluf", "Publish", "content", 4,
            ["L1-905", "L3-901", "L3-902", "L3-903"],
            "markdown",
            "Draft Part 1 (600-900 words): open with a punchy <=16-word first sentence (zero throat-clearing), place a verified number+unit and the primary keyword inside the first 60 words, state the BLUF value promise, stakes, benefit-before-feature framing, executive roadmap, and a clear above-the-fold CTA/next-step cue.",
            "Write Part 1 (600-900 words, natural human prose, zero throat-clearing openers like 'In today's world' or 'When it comes to'):\n"
            "- First sentence MUST be <= 16 words and state the concrete core outcome.\n"
            "- Within the first 60 words, include BOTH the primary keyword ({{keyword}}) AND a concrete verified number with units (%, ms, hours, days, $, or x).\n"
            "- Deliver the BLUF promise, benefit-before-feature framing ('so you can...', 'without...', 'reduce...'), who this is for, an executive roadmap, and a clear above-the-fold CTA/value promise.\n"
            "- Keep multi-sentence paragraphs under each H2/H3 (single-sentence sections <= 20%, varied sentence lengths).\n"
            "Ground in outline {{row.L3-901.master_outline_multipart}}, draft plan {{row.L3-902.part_by_part_draft_plan}}, internal links {{row.L3-903.internal_linking_graph_plan}}, and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_LONGFORM_PART_MIN", "VAL_ANTI_CHUNKING", "VAL_FACT_JUDGE"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
        ),
        make_v3_field(
            "L4-902", "longform_part_02_core_deep_dive", "Publish", "content", 4,
            ["L1-905", "L3-902", "L3-903", "L4-901"],
            "markdown",
            "Draft Part 2 (900-1,400 words): deep foundational mechanics, real-world constraints, >=3 concrete metrics with units per 500 words, an explicit practitioner analogy ('Think of ... like a ...' / 'Just as ...'), a 'Rule of thumb:' heuristic, explicit trade-offs, and embedded contextual [anchor](/slug) internal links from L3-903.",
            "Write Part 2 (900-1,400 words) continuing smoothly from {{row.L4-901.longform_part_01_intro_bluf}}:\n"
            "- Include an explicit practitioner analogy using 'Think of ... like a ...' or 'Just as ...' to clarify the core mechanism.\n"
            "- Include a concrete 'Rule of thumb:' heuristic practitioners can apply immediately.\n"
            "- Include concrete numbers with units, real-world constraints, and explicit trade-offs ('compared to', 'versus', 'instead of').\n"
            "- Embed at least 2 contextual Markdown internal links `[anchor text](/slug)` taken directly from {{row.L3-903.internal_linking_graph_plan}}.\n"
            "Follow {{row.L3-902.part_by_part_draft_plan}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_LONGFORM_PART_MIN", "VAL_ANTI_CHUNKING", "VAL_FACT_JUDGE"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
        ),
        make_v3_field(
            "L4-903", "longform_part_03_framework_or_process", "Publish", "content", 4,
            ["L1-905", "L3-902", "L4-902"],
            "markdown",
            "Draft Part 3 (900-1,400 words): step-by-step methodology, explicit Markdown comparison table (| Criterion | ... |), 'Rule of thumb:' heuristic or practitioner analogy, concrete specs/walkthrough, and contextual internal links.",
            "Write Part 3 (900-1,400 words) continuing from {{row.L4-902.longform_part_02_core_deep_dive}}:\n"
            "- Deliver a concrete step-by-step framework/walkthrough (Step 1..Step N with concrete metrics/timeframes/specs).\n"
            "- Include a structured Markdown comparison table (`| Criterion | Approach A | Approach B | Trade-Off |`) comparing alternatives transparently.\n"
            "- Include an explicit 'Rule of thumb:' heuristic or 'Think of ... like a ...' mental model.\n"
            "- Preserve natural multi-sentence rhythm (single-sentence sections <= 20%, varied sentence lengths).\n"
            "Follow blueprint {{row.L3-902.part_by_part_draft_plan}} tailored to {{content_type_profile}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_LONGFORM_PART_MIN", "VAL_ANTI_CHUNKING", "VAL_FACT_JUDGE"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
        ),
        make_v3_field(
            "L4-904", "longform_part_04_proof_cases_data", "Publish", "content", 4,
            ["L1-000", "L1-905", "L3-902", "L4-903"],
            "markdown",
            "Draft Part 4 (800-1,200 words): non-commodity proof, worked numeric ROI/benchmark calculation with baseline vs after metrics, concrete worked example/case breakdown, and explicit trade-offs & edge-case lessons.",
            "Write Part 4 (800-1,200 words) extending {{row.L4-903.longform_part_03_framework_or_process}}:\n"
            "- Include a concrete worked numeric ROI, total-cost-of-ownership, or performance benchmark calculation (baseline vs after, break-even window, >=5 numbers with explicit units).\n"
            "- Present a detailed worked example / case scenario ('For example', 'Baseline vs. After', 'Benchmark') grounded strictly in supplied context without inventing fake testimonials.\n"
            "- State explicit trade-offs ('compared to', 'break-even', 'ownership cost') and lessons from failure.\n"
            "Follow {{row.L3-902.part_by_part_draft_plan}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_LONGFORM_PART_MIN", "VAL_ANTI_CHUNKING", "VAL_FACT_JUDGE"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
        ),
        make_v3_field(
            "L4-905", "longform_part_05_pitfalls_and_advanced", "Publish", "content", 4,
            ["L1-905", "L3-902", "L4-904"],
            "markdown",
            "Draft Part 5 (700-1,100 words): failure-mode & troubleshooting Markdown matrix, common mistakes, advanced tactics, and an explicit 'When NOT to Use' decision section detailing real trade-offs & limitations.",
            "Write Part 5 (700-1,100 words) extending {{row.L4-904.longform_part_04_proof_cases_data}}:\n"
            "- Include a structured Markdown failure-mode & troubleshooting matrix (`| Failure Mode / Mistake | Early Signal | Root Cause | Concrete Fix |`).\n"
            "- Include a dedicated H3 section explicitly titled with 'When NOT to Use' detailing concrete limitations, downsides, and scenarios where buyers should choose an alternative.\n"
            "- Include advanced practitioner heuristics and quantitative thresholds with units.\n"
            "Follow {{row.L3-902.part_by_part_draft_plan}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_LONGFORM_PART_MIN", "VAL_ANTI_CHUNKING", "VAL_FACT_JUDGE"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
        ),
        make_v3_field(
            "L4-906", "longform_part_06_conclusion_cta", "Publish", "content", 4,
            ["L1-905", "L3-902", "L4-905"],
            "markdown",
            "Draft Part 6 (400-700 words): crisp benefit-first synthesis, immediate actionable next-step checklist/scorecard, risk-reversal reminder, and a specific action-verb + concrete-deliverable CTA matched to {{content_type_profile}}.",
            "Write Part 6 (400-700 words) concluding {{row.L4-905.longform_part_05_pitfalls_and_advanced}}:\n"
            "- Provide a concrete, numbered immediate next-step checklist / evaluation scorecard readers can execute today.\n"
            "- Reinforce benefit-before-feature outcomes ('so you can...', 'without...', 'eliminate...') and any applicable written risk reversal / SLA.\n"
            "- End with a specific action-verb + concrete-deliverable CTA (e.g., 'Schedule your 30-minute architecture audit', 'Start your 14-day benchmark plan' — NEVER vague 'Learn More' or 'Click Here').\n"
            "Follow {{row.L3-902.part_by_part_draft_plan}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_NON_EMPTY", "VAL_ANTI_CHUNKING"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
        ),
        make_v3_field(
            "L4-907", "faq_human_ux_section", "Publish", "content", 4,
            ["L1-905", "L2-902", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"],
            "json",
            "Write 10-15 deep, genuinely helpful human FAQs for EVERY page, directly grounded in and referencing the exact content written in Parts 01-06 above (zero contradictions, zero generic filler). Cover remaining fan-out sub-queries, objections, pricing, timelines, and edge cases (visible UX copy, NOT retired FAQPage rich-snippet spam).",
            "Return STRICT JSON ONLY with exact top-level keys:\n"
            "- `summary`: 1-sentence summary of the page-grounded FAQs\n"
            "- `items`: array of 10 to 15 Q&A objects, EACH with exact keys `question` (specific natural reader/buyer question), `answer` (2-4 concrete grounded sentences citing exact figures/mechanisms from Parts 01-06 with zero contradictions), `grounded_in` (exact source part ID such as `\"L4-901\"`..`\"L4-906\"` covering all 6 parts across the list), and `fan_out_subquery_covered` (string from L2-902 or objectional edge case)\n"
            "- `confidence`: float 0..1\n"
            "NEVER emit retired FAQPage or HowTo JSON-LD markup. Derive strictly from Parts 01-06 ({{row.L4-901.longform_part_01_intro_bluf}}, {{row.L4-902.longform_part_02_core_deep_dive}}, {{row.L4-903.longform_part_03_framework_or_process}}, {{row.L4-904.longform_part_04_proof_cases_data}}, {{row.L4-905.longform_part_05_pitfalls_and_advanced}}, {{row.L4-906.longform_part_06_conclusion_cta}}) and fan-out lattice {{row.L2-902.query_fan_out_lattice}} for {{keyword}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_JSON_VALID", "VAL_LIST_RANGE_10_15", "VAL_FACT_JUDGE"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
            escalation_eligible=True,
            json_schema={
                "type": "object",
                "required": ["summary", "items"],
                "additionalProperties": True,
                "properties": {
                    "summary": {"type": "string"},
                    "items": {
                        "type": "array",
                        "minItems": 10,
                        "maxItems": 15,
                        "items": {
                            "type": "object",
                            "required": ["question", "answer", "grounded_in"],
                            "properties": {
                                "question": {"type": "string"},
                                "answer": {"type": "string"},
                                "grounded_in": {"type": "string"},
                                "fan_out_subquery_covered": {"type": "string"},
                            },
                        },
                    },
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
            must_do=[
                "Derive every FAQ directly from the text, claims, data, pricing, and objections present in Parts 01-06 above.",
                "Reference specific sections/details from the page without contradicting the body copy.",
                "Cover remaining query fan-out sub-queries relevant to this exact page and content type.",
            ],
            must_not_do=[
                "Do not output generic template FAQs unrelated to the page text above.",
                "Do not emit retired FAQPage JSON-LD rich-snippet spam.",
                "Do not contradict figures, timelines, or promises stated in Parts 01-06.",
            ],
        ),
        make_v3_field(
            "L4-908", "objection_snapping_microcopy", "Publish", "content", 4,
            ["L1-905", "L3-905", "L4-906"],
            "json",
            "Generate >=5 concise risk-reversal, fit/sizing, transparent pricing, timeline, and written guarantee microcopy items placed immediately next to every primary CTA.",
            "Return STRICT JSON ONLY with exact top-level keys:\n"
            "- `summary`: 1-sentence overview of how the CTA microcopy removes buyer friction\n"
            "- `items`: array of >=5 objects, EACH with exact keys `cta_context` (e.g., \"Hero Primary CTA\", \"Offer Stack CTA\", \"Comparison Table CTA\", \"Proof & Guarantee CTA\", \"Conclusion CTA\"), `microcopy` (8-20 words stating concrete no-obligation, zero hidden fees, written warranty/guarantee, cancel-anytime, or timeline assurance), and `objection_resolved` (specific hesitation neutralized)\n"
            "- `confidence`: float 0..1\n"
            "Align strictly to {{content_type_profile}}, offer stack {{row.L3-905.conversion_offer_stack}}, closing {{row.L4-906.longform_part_06_conclusion_cta}}, and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_JSON_VALID", "VAL_LIST_MIN_5"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
            council_preset="mix_persuasion_cro_heavy",
            json_schema={
                "type": "object",
                "required": ["summary", "items"],
                "additionalProperties": True,
                "properties": {
                    "summary": {"type": "string"},
                    "items": {
                        "type": "array",
                        "minItems": 5,
                        "items": {
                            "type": "object",
                            "required": ["cta_context", "microcopy"],
                            "properties": {
                                "cta_context": {"type": "string"},
                                "microcopy": {"type": "string"},
                                "objection_resolved": {"type": "string"},
                            },
                        },
                    },
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
            content_types=COMMERCIAL_CONTENT_TYPES,
        ),
        make_v3_field(
            "L4-909", "anti_chunking_rhythm_score", "Publish", "deterministic_tool", 4,
            ["L1-905", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"],
            "json",
            "Deterministic tool: compute real prose rhythm metrics across Parts 01-06 (`single_sentence_section_ratio <= 0.20`, `sentence_len_std_words >= 4`, banned AI-slop phrase scan).",
            "Deterministically score prose rhythm across {{row.L4-901.longform_part_01_intro_bluf}}, {{row.L4-902.longform_part_02_core_deep_dive}}, {{row.L4-903.longform_part_03_framework_or_process}}, {{row.L4-904.longform_part_04_proof_cases_data}}, {{row.L4-905.longform_part_05_pitfalls_and_advanced}}, and {{row.L4-906.longform_part_06_conclusion_cta}}.",
            "deterministic_tool_tier", ["VAL_JSON_VALID", "VAL_ANTI_CHUNKING"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
        ),
        make_v3_field(
            "L4-910", "entity_schema_graph_2026", "Publish", "derived", 4,
            ["L1-001", "L1-002", "L1-903", "L1-905", "L4-301", "L4-303", "L4-901"],
            "json",
            "Generate linked JSON-LD @graph using ONLY active 2026 priority types (Organization, Person, Product, Service, Article, LocalBusiness, WebPage, BreadcrumbList) with unique @id values.",
            "Return STRICT JSON ONLY with exact top-level keys:\n"
            "- `summary`: 1-sentence description of the active entity graph\n"
            "- `json_ld`: `{\"@context\": \"https://schema.org\", \"@graph\": [...]}` where every node has `@type` and unique `@id` using ONLY active 2026 types (`Organization`, `Person`, `Product`, `Service`, `Article`, `LocalBusiness`, `WebPage`, `BreadcrumbList`)\n"
            "- `items`: concise list of emitted `@type` summaries\n"
            "- `confidence`: float 0..1\n"
            "HARD FAIL: NEVER emit retired FAQPage or HowTo `@type` entries anywhere in `json_ld` or `items`.\n"
            "Build for {{content_type_profile}} targeting {{row.L1-001.keyword}} ({{row.L1-002.location}}) using title {{row.L4-301.seo_meta_title}}, slug {{row.L4-303.canonical_url_slug}}, site {{row.L1-903.overall_site_description}}, intro {{row.L4-901.longform_part_01_intro_bluf}}, and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_NO_RETIRED_SCHEMA"],
            json_schema={
                "type": "object",
                "required": ["summary", "json_ld"],
                "additionalProperties": True,
                "properties": {
                    "summary": {"type": "string"},
                    "json_ld": {
                        "type": "object",
                        "required": ["@context", "@graph"],
                        "properties": {
                            "@context": {"type": "string"},
                            "@graph": {"type": "array", "minItems": 1},
                        },
                    },
                    "items": {"type": "array"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        ),
        make_v3_field(
            "L4-911", "agentic_commerce_feed_attrs", "Publish", "derived", 4,
            ["L1-001", "L1-901", "L1-905", "L3-905"],
            "json",
            "Produce Merchant Center / UCP / Shopify Catalog / Stripe ACP attributes: conversational Q&As, compatible accessories, substitutes, handling_cutoff_time, minimum_order_value, loyalty labels, and 500x500+ image floor.",
            "Generate agentic commerce feed attributes for {{row.L1-001.keyword}} ({{row.L1-901.content_type_profile}}) aligned to offer stack {{row.L3-905.conversion_offer_stack}} and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "VAL_IMAGE_500_FLOOR"], ["HF_JSON_SCHEMA_STRICT"],
            content_types=COMMERCIAL_CONTENT_TYPES,
        ),
    ])

    # =========================================================================
    # L5 (14 active — ONLY L5-901..L5-914; Fish Audio TTS; explicit render_tier)
    # =========================================================================
    fields.extend([
        make_v3_field(
            "L5-901", "visual_brand_art_direction", "Media", "media", 5,
            ["L1-901", "L1-905", "L4-901"],
            "json",
            "Define cohesive visual system: color hex palette, lighting mood, illustration style, typography hierarchy, photography lens language, and global negative constraints.",
            "Create visual art direction bible for {{row.L1-901.content_type_profile}} on {{keyword}} using intro {{row.L4-901.longform_part_01_intro_bluf}} and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_IMAGE_NEGATIVE_PROMPT"],
            render_tier=None,
            council_preset="mix_visual_cinema_director",
        ),
        make_v3_field(
            "L5-902", "hero_image_prompt_pro", "Media", "media", 5,
            ["L1-905", "L4-901", "L5-901"],
            "json",
            "Ultra-detailed hero image generation prompt: subject, action, setting, camera/lens, lighting rig, composition/rule-of-thirds, color grading, aspect ratios (16:9, 1:1, 4:5), min 1024x1024 (>=500x500 floor), alt text, filename slug, and negative prompt.",
            "Generate production-ready hero image prompt pack aligned with {{row.L5-901.visual_brand_art_direction}}, intro {{row.L4-901.longform_part_01_intro_bluf}}, and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "VAL_IMAGE_500_FLOOR"], ["HF_JSON_SCHEMA_STRICT", "HF_IMAGE_NEGATIVE_PROMPT"],
            render_tier="image_render_tier",
        ),
        make_v3_field(
            "L5-903", "editorial_illustration_prompts", "Media", "media", 5,
            ["L1-905", "L3-901", "L3-902", "L5-901"],
            "json",
            "Create 4-6 custom editorial illustration prompts mapped 1:1 to major article parts (exact metaphor, foreground/background layers, style tokens, aspect ratio, caption, descriptive alt text, negative prompt).",
            "Generate part-by-part illustration prompts for outline {{row.L3-901.master_outline_multipart}} and draft plan {{row.L3-902.part_by_part_draft_plan}} locked to {{row.L5-901.visual_brand_art_direction}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "VAL_LIST_MIN_5"], ["HF_JSON_SCHEMA_STRICT", "HF_IMAGE_NEGATIVE_PROMPT"],
            render_tier="image_render_tier",
        ),
        make_v3_field(
            "L5-904", "infographic_data_viz_spec", "Media", "media", 5,
            ["L1-905", "L4-904", "L5-901"],
            "json",
            "Design infographic & data-visualization specs: exact chart type, verified data series, annotation callouts, visual hierarchy prompt, responsive mobile layout, and accessible long-desc alt text.",
            "Build data-viz and infographic prompts from {{row.L4-904.longform_part_04_proof_cases_data}} locked to {{row.L5-901.visual_brand_art_direction}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_IMAGE_NEGATIVE_PROMPT"],
            render_tier="image_render_tier",
        ),
        make_v3_field(
            "L5-905", "pdp_narrative_gallery_prompts", "Media", "media", 5,
            ["L1-905", "L3-905", "L5-901"],
            "json",
            "Build 4-shot 2026 CRO product/service gallery prompts: (1) core utility, (2) real-world scale/context, (3) durability/fear-reversal proof, (4) close-up craftsmanship/specs.",
            "Generate 4-shot narrative gallery prompts for {{content_type_profile}} aligned to offer stack {{row.L3-905.conversion_offer_stack}}, art direction {{row.L5-901.visual_brand_art_direction}}, and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "VAL_IMAGE_500_FLOOR"], ["HF_JSON_SCHEMA_STRICT", "HF_IMAGE_NEGATIVE_PROMPT"],
            render_tier="image_render_tier",
            content_types=COMMERCIAL_CONTENT_TYPES,
        ),
        make_v3_field(
            "L5-906", "social_thumbnail_variants", "Media", "media", 5,
            ["L1-905", "L4-906", "L5-901"],
            "json",
            "Generate 5+ distinct visual hook variants for YouTube, Discover, and social creative-led retrieval (different compositions, emotion, contrast, zero clickbait deception).",
            "Create diverse social/thumbnail prompt variants for {{keyword}} anchored to {{row.L4-906.longform_part_06_conclusion_cta}}, {{row.L5-901.visual_brand_art_direction}}, and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "VAL_LIST_MIN_5"], ["HF_JSON_SCHEMA_STRICT", "HF_IMAGE_NEGATIVE_PROMPT"],
            render_tier="image_render_tier",
        ),
        make_v3_field(
            "L5-907", "video_creative_brief", "Media", "media", 5,
            ["L1-901", "L1-905", "L4-901", "L5-901"],
            "json",
            "Define full video strategy brief: target runtime, format (16:9 main + 9:16 cutdowns), 3-second hook, retention beats, audience intent, and CTA destination.",
            "Create video creative brief tailored to {{row.L1-901.content_type_profile}} on {{keyword}} grounded in {{row.L4-901.longform_part_01_intro_bluf}}, {{row.L5-901.visual_brand_art_direction}}, and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            render_tier=None,
        ),
        make_v3_field(
            "L5-908", "video_scene_storyboard_json", "Media", "media", 5,
            ["L1-905", "L4-906", "L5-907"],
            "json",
            "Shot-by-shot storyboard JSON: scene_id, start_sec, end_sec, framing, camera movement, B-roll/animation visual, on-screen kinetic text, transition, and SFX cue.",
            "Build complete shot-by-shot storyboard from {{row.L5-907.video_creative_brief}} and closing CTA {{row.L4-906.longform_part_06_conclusion_cta}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID", "VAL_LIST_MIN_5"], ["HF_JSON_SCHEMA_STRICT"],
            render_tier=None,
            council_preset="mix_visual_cinema_director",
        ),
        make_v3_field(
            "L5-909", "video_ai_generation_prompts", "Media", "media", 5,
            ["L1-905", "L5-901", "L5-908"],
            "json",
            "Per-scene AI video model prompts: exact subject/action, camera dolly/pan/zoom vector, lighting continuity, character/seed lock, start-frame image prompt, duration (4/8/12s), fps, and negative prompt.",
            "Expand every scene in {{row.L5-908.video_scene_storyboard_json}} into production AI video prompts locked to {{row.L5-901.visual_brand_art_direction}} and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID", "VAL_LIST_MIN_5"], ["HF_JSON_SCHEMA_STRICT", "HF_IMAGE_NEGATIVE_PROMPT"],
            render_tier="video_render_tier",
        ),
        make_v3_field(
            "L5-910", "voiceover_full_script_ssml", "Media", "media", 5,
            ["L1-905", "L5-908"],
            "text",
            "Full human-sounding voiceover script synchronized to storyboard timestamps with SSML <speak> & <break> pauses, emphasis markers, pacing notes (WPM), pronunciation guides, and Fish Audio tone cues.",
            "Write synchronized SSML voiceover script for {{row.L5-908.video_scene_storyboard_json}} in the brand voice defined by {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_NON_EMPTY", "VAL_SSML_VOICE_READY"], ["HF_NO_EMPTY_OUTPUT", "HF_ANTI_AI_SLOP"],
            render_tier="tts_tier",
        ),
        make_v3_field(
            "L5-911", "voice_casting_and_prosody_profile", "Media", "media", 5,
            ["L1-905", "L5-910"],
            "json",
            "Detailed Fish Audio TTS voice casting & prosody profile: voice archetype, age range, accent/locale, target WPM, emotional arc per scene, Fish Audio reference voice / prosody tags (speed, volume, temperature, top_p, emotion cues for s2.1-pro / drama-3), and alternate A/B voice.",
            "Define Fish Audio TTS voice casting and prosody profile (reference voice, speed, temperature, top_p, emotion cues) for {{row.L5-910.voiceover_full_script_ssml}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            render_tier="tts_tier",
        ),
        make_v3_field(
            "L5-912", "audio_sound_design_and_music_spec", "Media", "media", 5,
            ["L1-905", "L5-908", "L5-911"],
            "json",
            "Music & sound design spec: genre/mood/BPM, instrument palette, AI music prompt, SFX timestamp table, voiceover ducking level (-18 dB to -12 dB), and loudness target (-14 LUFS).",
            "Create audio, SFX, and music mixing spec synchronized with {{row.L5-908.video_scene_storyboard_json}}, voice profile {{row.L5-911.voice_casting_and_prosody_profile}}, and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            render_tier="tts_tier",
        ),
        make_v3_field(
            "L5-913", "video_captions_srt_and_chapters", "Media", "media", 5,
            ["L1-905", "L5-910"],
            "json",
            "Generate accessible SRT/VTT caption cue structure, YouTube timestamped chapters, thumbnail pairing, and VideoObject JSON-LD metadata.",
            "Generate captions, chapters, and VideoObject metadata for {{row.L5-910.voiceover_full_script_ssml}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            render_tier=None,
        ),
        make_v3_field(
            "L5-914", "shortform_repurpose_cutdowns", "Media", "media", 5,
            ["L1-905", "L5-908", "L5-910"],
            "json",
            "Produce 3-5 vertical 9:16 cutdown specs (30-60s each) with distinct opening hooks, captions, voiceover trims, and social CTAs.",
            "Derive 3-5 vertical 9:16 cutdowns from {{row.L5-908.video_scene_storyboard_json}} and {{row.L5-910.voiceover_full_script_ssml}} aligned to {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
            render_tier="video_render_tier",
        ),
    ])

    # =========================================================================
    # L6 (7 active): Deterministic Telemetry Tools + Factual Judge + Manifests
    # =========================================================================
    fields.extend([
        make_v3_field(
            "L6-901", "ssr_raw_html_parity_check", "Audit", "deterministic_tool", 6,
            ["L1-905", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-907", "L4-910"],
            "json",
            "Deterministic tool: compile semantic SSR HTML from Parts 01-06 + FAQs + JSON-LD and compute true raw-HTML vs prose token coverage (>=90%) plus JSON-LD @graph verification.",
            "Deterministically build semantic SSR HTML and measure raw-HTML token parity across {{row.L4-901.longform_part_01_intro_bluf}}, {{row.L4-902.longform_part_02_core_deep_dive}}, {{row.L4-903.longform_part_03_framework_or_process}}, {{row.L4-904.longform_part_04_proof_cases_data}}, {{row.L4-905.longform_part_05_pitfalls_and_advanced}}, {{row.L4-906.longform_part_06_conclusion_cta}}, {{row.L4-907.faq_human_ux_section}}, and {{row.L4-910.entity_schema_graph_2026}}.",
            "deterministic_tool_tier", ["VAL_JSON_VALID", "VAL_SSR_PARITY_90"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L6-902", "cwv_field_p75_bundle", "Audit", "deterministic_tool", 6,
            ["L1-007", "L1-905", "L6-901"],
            "json",
            "Deterministic tool: validate real supplied field p75 Core Web Vitals (INP<=200ms, LCP<=2500ms, CLS<=0.10) or emit honest `PRE_PUBLISH_NO_FIELD_RUM` with static HTML payload diagnostics.",
            "Deterministically evaluate supplied field RUM p75 CWV for {{row.L1-007.site_base_url}} using SSR payload {{row.L6-901.ssr_raw_html_parity_check}} (or emit honest PRE_PUBLISH_NO_FIELD_RUM).",
            "deterministic_tool_tier", ["VAL_JSON_VALID", "VAL_CWV_P75"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L6-903", "shopify_web_pixel_audit", "Audit", "deterministic_tool", 6,
            ["L1-007", "L1-905", "L2-904"],
            "json",
            "Deterministic tool: validate supplied purchase conversion pixel events (<2% store variance) or emit honest `PRE_PUBLISH_AWAITING_STORE_EVENTS` with pixel deduplication contract.",
            "Deterministically audit Web Pixel purchase tracking events for {{row.L1-007.site_base_url}} against CRO baseline {{row.L2-904.device_segmented_cro_baseline}} (or emit honest PRE_PUBLISH_AWAITING_STORE_EVENTS).",
            "deterministic_tool_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_TRACKING_VARIANCE"],
            content_types=COMMERCIAL_CONTENT_TYPES,
        ),
        make_v3_field(
            "L6-904", "pmax_governance_config", "Audit", "audit", 6,
            ["L1-905", "L4-911"],
            "json",
            "Output paid media protection config: PMax GENERATE_IMAGE_EXTRACTION OPTED_OUT flag, 1P customer list exclusions, High/Low priority, and AI Max negatives.",
            "Generate PMax & AI Max governance config for {{keyword}} aligned to agentic feed {{row.L4-911.agentic_commerce_feed_attrs}} and Site-DNA {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
            content_types=COMMERCIAL_CONTENT_TYPES,
        ),
        make_v3_field(
            "L6-501", "editorial_and_factual_quality_report", "Audit", "audit", 6,
            ["L1-905", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-907", "L4-910"],
            "json",
            "Audit factual grounding, compliance alignment, zero-contradiction FAQ integrity, anti-slop cleanliness, and active 2026 schema validity across all authored L4 content.",
            "Perform comprehensive editorial, factual, and compliance audit across {{row.L4-901.longform_part_01_intro_bluf}}, {{row.L4-902.longform_part_02_core_deep_dive}}, {{row.L4-903.longform_part_03_framework_or_process}}, {{row.L4-904.longform_part_04_proof_cases_data}}, {{row.L4-905.longform_part_05_pitfalls_and_advanced}}, {{row.L4-906.longform_part_06_conclusion_cta}}, {{row.L4-907.faq_human_ux_section}}, and {{row.L4-910.entity_schema_graph_2026}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "judge_tier", ["VAL_JSON_VALID", "VAL_FACT_JUDGE"], ["HF_JSON_SCHEMA_STRICT"],
            escalation_eligible=True,
        ),
        make_v3_field(
            "L6-502", "unified_publish_manifest", "Audit", "deterministic_tool", 6,
            ["L1-905", "L4-301", "L4-302", "L4-303", "L4-901", "L4-906", "L4-907", "L4-910", "L5-902", "L5-909", "L5-910", "L6-501", "L6-901"],
            "json",
            "Deterministic tool: assemble the canonical CMS-ready publish manifest linking SEO metadata, multipart body, grounded FAQs, 2026 JSON-LD, primary media specs, quality report, and SSR audit.",
            "Deterministically assemble unified publish manifest from {{row.L4-301.seo_meta_title}}, {{row.L4-302.seo_meta_description}}, {{row.L4-303.canonical_url_slug}}, {{row.L4-901.longform_part_01_intro_bluf}}, {{row.L4-906.longform_part_06_conclusion_cta}}, {{row.L4-907.faq_human_ux_section}}, {{row.L4-910.entity_schema_graph_2026}}, {{row.L5-902.hero_image_prompt_pro}}, {{row.L5-909.video_ai_generation_prompts}}, {{row.L5-910.voiceover_full_script_ssml}}, {{row.L6-501.editorial_and_factual_quality_report}}, and {{row.L6-901.ssr_raw_html_parity_check}}.",
            "deterministic_tool_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L6-515", "multimodal_asset_production_queue", "Audit", "deterministic_tool", 6,
            ["L1-905", "L5-901", "L5-902", "L5-903", "L5-904", "L5-906", "L5-907", "L5-908", "L5-909", "L5-910", "L5-911", "L5-912", "L5-913", "L5-914"],
            "json",
            "Deterministic tool: compile the ordered multimodal render queue binding every image, video, and Fish Audio TTS asset to its abstract render_tier and style-lock token.",
            "Deterministically assemble multimodal render production queue from {{row.L5-901.visual_brand_art_direction}}, {{row.L5-902.hero_image_prompt_pro}}, {{row.L5-903.editorial_illustration_prompts}}, {{row.L5-904.infographic_data_viz_spec}}, {{row.L5-906.social_thumbnail_variants}}, {{row.L5-909.video_ai_generation_prompts}}, {{row.L5-910.voiceover_full_script_ssml}}, {{row.L5-911.voice_casting_and_prosody_profile}}, {{row.L5-912.audio_sound_design_and_music_spec}}, and {{row.L5-914.shortform_repurpose_cutdowns}}.",
            "deterministic_tool_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
    ])

    # =========================================================================
    # L7 (4 active): Omnichannel Distribution, Cluster Spokes, Freshness, Experiments
    # =========================================================================
    fields.extend([
        make_v3_field(
            "L7-601", "omnichannel_distribution_pack", "Expansion", "derived", 7,
            ["L1-905", "L4-901", "L4-904", "L4-906", "L5-906", "L5-914"],
            "json",
            "Repurpose the flagship page into zero-slop newsletter blurbs, social carousels, executive summary posts, and short-form hook pairings aligned to the site's channels.",
            "Build omnichannel distribution pack from {{row.L4-901.longform_part_01_intro_bluf}}, {{row.L4-904.longform_part_04_proof_cases_data}}, {{row.L4-906.longform_part_06_conclusion_cta}}, {{row.L5-906.social_thumbnail_variants}}, and {{row.L5-914.shortform_repurpose_cutdowns}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "writer_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT", "HF_ANTI_AI_SLOP"],
        ),
        make_v3_field(
            "L7-604", "topic_cluster_spoke_expansion_plan", "Expansion", "derived", 7,
            ["L1-905", "L2-902", "L3-903", "L4-907"],
            "json",
            "Architect non-cannibalizing hub-and-spoke follow-up URLs expanding unmet fan-out sub-queries and deep FAQ threads with reciprocal internal link plans.",
            "Create topic-cluster spoke expansion plan from fan-out lattice {{row.L2-902.query_fan_out_lattice}}, link graph {{row.L3-903.internal_linking_graph_plan}}, and grounded FAQs {{row.L4-907.faq_human_ux_section}} under {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "reasoning_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L7-608", "content_freshness_and_decay_schedule", "Expansion", "derived", 7,
            ["L1-902", "L1-905", "L2-901", "L6-502"],
            "json",
            "Define update-window-safe refresh triggers, telemetry review cadence, and decay prevention milestones (suppressing reactive rewrites during active Google rollouts).",
            "Build content freshness and decay schedule using update window {{row.L1-902.google_update_window_tag}}, GenAI surface posture {{row.L2-901.gsc_genai_surface_metrics}}, publish manifest {{row.L6-502.unified_publish_manifest}}, and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
        make_v3_field(
            "L7-612", "langfuse_experiment_and_ab_test_plan", "Expansion", "derived", 7,
            ["L1-905", "L4-301", "L6-501", "L6-502"],
            "json",
            "Generate structured A/B experiment hypotheses (title/CTR, hero/CTA, segmented by device/channel) and Langfuse prompt/routing feedback metrics.",
            "Produce Langfuse & CRO A/B experiment plan for {{row.L4-301.seo_meta_title}} using quality report {{row.L6-501.editorial_and_factual_quality_report}}, publish manifest {{row.L6-502.unified_publish_manifest}}, and {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            "extractor_tier", ["VAL_JSON_VALID"], ["HF_JSON_SCHEMA_STRICT"],
        ),
    ])

    return fields


# ---------------------------------------------------------------------------
# Retire all 176 legacy v1 fields cleanly (preserving audit lineage, zero bias/model_ids)
# ---------------------------------------------------------------------------
def _replacement_for_retired_v1(field_id: str, waterfall_level: int, section: str) -> str:
    if field_id == "L4-346":
        return "L4-907 + L4-910"
    if waterfall_level == 1:
        return "L1-000 + L1-905 + L1-005"
    if waterfall_level == 2:
        return "L2-102 + L2-902"
    if waterfall_level == 3:
        return "L3-901 + L3-902 + L3-903"
    if waterfall_level == 4:
        if field_id in ("L4-304", "L4-308", "L4-309", "L4-310", "L4-311", "L4-312", "L4-313", "L4-314", "L4-315", "L4-316", "L4-319"):
            return "L4-901..L4-906"
        if field_id in ("L4-305", "L4-318"):
            return "L4-907"
        if field_id in ("L4-307", "L4-347", "L4-348"):
            return "L4-910"
        return "L4-901..L4-908"
    if waterfall_level == 5:
        return "L5-901..L5-914"
    if waterfall_level == 6:
        return "L6-501 + L6-502 + L6-515 + L6-901..L6-904"
    if waterfall_level == 7:
        return "L7-601 + L7-604 + L7-608 + L7-612"
    return "L1-905"


def _scrub_legacy_subject_bias(text: str) -> str:
    if not isinstance(text, str):
        return text
    cleaned = (
        text.replace(
            "for the local-service publishing system.",
            "for the target website, inferred domain vertical, and {{content_type_profile}} archetype.",
        )
        .replace(
            "for the local-service publishing system",
            "for the target website, inferred domain vertical, and {{content_type_profile}} archetype",
        )
        .replace(
            "Stay aligned to the local-service conversion goal.",
            "Stay aligned to the site's overall description, page archetype, and desired outcome.",
        )
        .replace("local-service", "target-domain")
        .replace("local_service", "local")
    )
    return cleaned


def retire_legacy_v1_field(f: dict[str, Any]) -> dict[str, Any]:
    fid = str(f["field_id"])
    lvl = int(f.get("waterfall_level") or 0)
    sec = str(f.get("section") or "Legacy")
    replaced_by = _replacement_for_retired_v1(fid, lvl, sec)

    if fid == "L4-346":
        note = (
            "Retired in Enterprise v2/v3 (2026): FAQPage organic rich results retired by Google. "
            "Replaced by L4-907 (human UX FAQ) + L4-910 (entity_schema_graph_2026)."
        )
    else:
        note = (
            f"Retired in Enterprise Waterfall v3.0 clean-slate refactor (legacy v1 split-brain column). "
            f"Replaced by {replaced_by}."
        )

    out_type = str(f.get("output_type") or "string")
    val_ids = list(f.get("validation_rule_ids") or (["VAL_JSON_VALID"] if out_type == "json" else ["VAL_NON_EMPTY"]))
    hf_ids = list(f.get("hard_fail_rule_ids") or (["HF_JSON_SCHEMA_STRICT"] if out_type == "json" else ["HF_NO_EMPTY_OUTPUT"]))

    return {
        "field_id": fid,
        "field_name": str(f.get("field_name") or ""),
        "section": sec,
        "field_mode": str(f.get("field_mode") or "derived"),
        "waterfall_level": lvl,
        "depends_on": [],
        "execution_policy": "deprecated_skip",
        "content_types": [],
        "system_instruction": {
            "objective": _scrub_legacy_subject_bias(str((f.get("system_instruction") or {}).get("objective") or f"Retired legacy column {fid}.")),
            "must_do": [],
            "must_not_do": ["Do not execute retired v1 column; route to replacement v3 column."],
        },
        "dynamic_prompt": f"[RETIRED v1 COLUMN {fid} -> replaced by {replaced_by}]",
        "execution_config": {
            "capability_tier": "deterministic_tool_tier",
            "render_tier": None,
            "temperature": 0.0,
            "max_tokens": 0,
            "thinking": {"enabled": False, "budget_tokens": 0, "reasoning_effort": "none"},
            "langfuse": {
                "enabled": False,
                "trace_name": f"waterfall_v2.retired.{fid}",
                "observation_type": "span",
                "tags": ["status:retired", f"level:L{lvl}"],
                "score_on_validation": False,
            },
            "council_deliberation": {
                "enabled": False,
                "trigger_mode": "escalation_only",
                "escalation_eligible": False,
                "council_preset": "mix_reasoning_writer_judge",
            },
        },
        "validation_rule_ids": val_ids,
        "hard_fail_rule_ids": hf_ids,
        "output_type": out_type,
        "json_schema": DEFAULT_JSON_SCHEMA if out_type == "json" else None,
        "is_active": False,
        "deprecation_note": note,
        "replaced_by": replaced_by,
    }


# ---------------------------------------------------------------------------
# Strict Left-to-Right Ordering & Dynamic Context Skeleton Injection
# ---------------------------------------------------------------------------
LEFTMOST_EXCEL_COLUMN_ORDER: list[str] = [
    "L1-000",  # Col 1 (Far Left): Single-cell structured Excel base brief
    "L1-903",  # Col 2: Overall site description
    "L1-901",  # Col 3: Content type / page archetype
    "L1-001",  # Col 4: Main target keyword
    "L1-904",  # Col 5: Page topics, subtopics & desired outcome
    "L1-002",  # Col 6: Target market / location (or Global)
    "L1-007",  # Col 7: Canonical site base URL
    "L1-902",  # Col 8: Google update window tag (deterministic tool)
    "L1-905",  # Col 9: LLM AI Dynamic Site-DNA & Prompt/System-Instruction Adapter
    "L1-005",  # Col 10: Audience & persona profile (first column downstream of L1-905)
]

PRE_SITE_DNA_L1_IDS: frozenset[str] = frozenset(
    {"L1-000", "L1-903", "L1-901", "L1-001", "L1-904", "L1-002", "L1-007", "L1-902", "L1-905"}
)

ALLOWED_WAVE0_SLOTS: frozenset[str] = frozenset(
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


def order_fields_left_to_right(fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order active columns strictly left-to-right; retired fields follow deterministically."""
    priority = {fid: idx for idx, fid in enumerate(LEFTMOST_EXCEL_COLUMN_ORDER)}

    def _sort_key(f: dict[str, Any]) -> tuple[int, int, int, str]:
        is_ret = 0 if f.get("is_active", True) else 1
        fid = str(f.get("field_id") or "")
        lvl = int(f.get("waterfall_level") or 99)
        if is_ret == 0 and fid in priority:
            return (0, 1, priority[fid], fid)
        return (is_ret, lvl, 100, fid)

    return sorted(fields, key=_sort_key)


def inject_left_to_right_row_refs(fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Embed subject-independent `dynamic_context_skeleton` and strict left-to-right
    `{{row.<dep_id>.<dep_name>}}` tokens while guaranteeing:
      - `L1-000` has ONLY `excel_base_brief` in `dynamic_context_skeleton` (zero self/forward refs).
      - `L1-903..L1-905` have ONLY the 6 raw intake slots (ZERO `dynamic_site_dna_and_prompt_adapter`!).
      - ONLY columns strictly downstream of `L1-905` (`L1-005` and `L2..L7`) include
        `llm_adapted_site_dna: "{{row.L1-905.dynamic_site_dna_and_prompt_adapter}}"`.
      - Every `{{...}}` in `dynamic_prompt` is either in `depends_on` or in `ALLOWED_WAVE0_SLOTS`.
    """
    ordered = order_fields_left_to_right(fields)
    by_id = {f["field_id"]: f for f in ordered if f.get("is_active", True)}
    enriched: list[dict[str, Any]] = []

    for f in ordered:
        if not f.get("is_active", True):
            enriched.append(f)
            continue
        out = dict(f)
        fid = out["field_id"]
        deps = list(out.get("depends_on") or [])
        tokens: list[str] = []
        for dep_id in deps:
            dep_obj = by_id.get(dep_id)
            dep_name = dep_obj["field_name"] if dep_obj else "value"
            tokens.append(f"{{{{row.{dep_id}.{dep_name}}}}}")

        si = dict(out.get("system_instruction") or {})
        si["skeleton_version"] = "enterprise_v4_dynamic_skeleton_4.8"
        si["subject_independence_rule"] = (
            "Adapt persona, domain terminology, proof standards, compliance boundaries, and visual/editorial tone "
            "dynamically from the uploaded Excel base brief, overall_site_description, content_type_profile, "
            "main keyword, page topics, and L1-905 LLM Site-DNA adaptation. Never assume an unstated industry."
        )
        if fid == "L1-000":
            si["dynamic_context_skeleton"] = {
                "excel_base_brief": "{{excel_base_brief}}",
            }
        elif fid in PRE_SITE_DNA_L1_IDS:
            si["dynamic_context_skeleton"] = {
                "excel_base_brief": "{{excel_base_brief}}",
                "overall_site_description": "{{overall_site_description}}",
                "content_type_profile": "{{content_type_profile}}",
                "main_keyword": "{{keyword}}",
                "page_topics_and_outcome": "{{page_topics_and_outcome}}",
                "target_market_or_location": "{{location}}",
            }
        else:
            si["dynamic_context_skeleton"] = {
                "excel_base_brief": "{{excel_base_brief}}",
                "overall_site_description": "{{overall_site_description}}",
                "content_type_profile": "{{content_type_profile}}",
                "main_keyword": "{{keyword}}",
                "page_topics_and_outcome": "{{page_topics_and_outcome}}",
                "target_market_or_location": "{{location}}",
                "llm_adapted_site_dna": "{{row.L1-905.dynamic_site_dna_and_prompt_adapter}}",
            }
        si["upstream_row_refs"] = tokens
        out["system_instruction"] = si

        dp = _scrub_legacy_subject_bias(str(out.get("dynamic_prompt") or "").rstrip())
        if fid not in PRE_SITE_DNA_L1_IDS and out.get("field_mode") != "deterministic_tool":
            if "Dynamic Site & Page Context Skeleton:" not in dp:
                skeleton_lines = [
                    "Dynamic Site & Page Context Skeleton:",
                    "  - Overall Site Description: {{overall_site_description}}",
                    "  - Page Archetype: {{content_type_profile}}",
                    "  - Main Keyword: {{keyword}}",
                    "  - Topics & Desired Outcome: {{page_topics_and_outcome}}",
                    "  - Target Market / Location: {{location}}",
                ]
                if "L1-905" in deps:
                    skeleton_lines.append(
                        "  - LLM Site-DNA & Prompt Adaptation: {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}"
                    )
                dp = f"{dp}\n\n" + "\n".join(skeleton_lines)
        missing_tokens = [t for t in tokens if t not in dp]
        if missing_tokens:
            ref_lines = "\n".join(f"  - {t}" for t in missing_tokens)
            dp = f"{dp}\n\nUpstream Same-Row Context (Left-to-Right):\n{ref_lines}"
        out["dynamic_prompt"] = dp
        enriched.append(out)
    return enriched


# ---------------------------------------------------------------------------
# Excel / CSV Master Template Spec (60 active columns; ZERO concrete model_id!)
# ---------------------------------------------------------------------------
def build_excel_intake_templates(active_fields: list[dict[str, Any]], out_dir: Path) -> dict[str, Any]:
    columns_spec: list[dict[str, Any]] = []
    for col_idx, f in enumerate(active_fields, start=1):
        fid = f["field_id"]
        if fid == "L1-000":
            col_role = "EXCEL_COL_1_STRUCTURED_BASE_BRIEF"
        elif fid in ("L1-903", "L1-901", "L1-001", "L1-904", "L1-002", "L1-007"):
            col_role = "EXCEL_LEFT_INTAKE_COLUMN"
        elif fid == "L1-902":
            col_role = "AUTO_GOOGLE_UPDATE_WINDOW_TAG"
        elif fid == "L1-905":
            col_role = "LLM_DYNAMIC_SITE_DNA_AND_PROMPT_ADAPTER"
        elif f.get("field_mode") == "deterministic_tool":
            col_role = f"DETERMINISTIC_TOOL_STAGE_L{f['waterfall_level']}"
        else:
            col_role = f"AUTO_WATERFALL_STAGE_L{f['waterfall_level']}"

        ec = f.get("execution_config") or {}
        si = f.get("system_instruction") or {}
        columns_spec.append({
            "excel_column_index": col_idx,
            "field_id": fid,
            "field_name": f["field_name"],
            "waterfall_level": f["waterfall_level"],
            "section": f["section"],
            "field_mode": f["field_mode"],
            "column_role": col_role,
            "output_type": f.get("output_type", "string"),
            "capability_tier": ec.get("capability_tier"),
            "render_tier": ec.get("render_tier"),
            "system_instruction_objective_skeleton": si.get("objective", ""),
            "has_dynamic_context_skeleton": "dynamic_context_skeleton" in si,
        })

    spec_doc = {
        "schema_version": "enterprise_v4_excel_intake_4.8",
        "subject_independent": True,
        "supported_upload_modes": {
            "single_first_column_mode": {
                "target_column": "L1-000 (excel_base_brief — Column A on the far left)",
                "accepted_formats": [
                    "Key: Value lines (Site Description: ... / Type: ... / Keyword: ... / Topics: ... / Outcome: ... / Market: ...)",
                    "JSON object in cell A",
                    "Pipe-separated or bullet-pointed brief in cell A",
                    "Freeform natural-language site & page description in cell A",
                ],
                "single_cell_skeleton_template": (
                    "Site Description: <describe website, business/domain, authority, brand voice>\n"
                    "Page Type: <landing_page_sales | main_service_page | informational_blog | technical_deep_dive>\n"
                    "Main Keyword: <primary target keyword>\n"
                    "Topics: <comma-separated subtopics or questions to cover>\n"
                    "Desired Outcome: <target conversion or reader action>\n"
                    "Target Market: <Global, country, or city>"
                ),
            },
            "multi_column_left_intake_mode": {
                "leftmost_columns": [
                    {"col": "A", "field_id": "L1-000", "field_name": "excel_base_brief", "required": False, "note": "Fill Col A alone OR fill Cols B-F"},
                    {"col": "B", "field_id": "L1-903", "field_name": "overall_site_description", "required": True},
                    {"col": "C", "field_id": "L1-901", "field_name": "content_type_profile", "required": True},
                    {"col": "D", "field_id": "L1-001", "field_name": "keyword", "required": True},
                    {"col": "E", "field_id": "L1-904", "field_name": "page_topics_and_outcome", "required": True},
                    {"col": "F", "field_id": "L1-002", "field_name": "location", "required": False, "default": "Global"},
                    {"col": "G", "field_id": "L1-007", "field_name": "site_base_url", "required": False, "default": "https://example.com"},
                ],
                "llm_adapter_column": {
                    "col": "I",
                    "field_id": "L1-905",
                    "field_name": "dynamic_site_dna_and_prompt_adapter",
                    "behavior": "LLM AI reads Cols A-F and dynamically updates system_instruction and dynamic_prompt skeletons across all downstream columns L1-005 and L2..L7.",
                },
            },
        },
        "total_columns_left_to_right": len(columns_spec),
        "columns": columns_spec,
    }

    (out_dir / "excel_intake_template_spec_v2.json").write_text(
        json.dumps(spec_doc, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    csv_path = out_dir / "waterfall_v2_excel_master_template.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([f"{c['field_id']}:{c['field_name']}" for c in columns_spec])
        writer.writerow([c["column_role"] for c in columns_spec])
        writer.writerow([
            f"L{c['waterfall_level']}|{c['capability_tier']}|{c['render_tier'] or 'none'}"
            for c in columns_spec
        ])
        writer.writerow([str(c["system_instruction_objective_skeleton"])[:220] for c in columns_spec])
        template_row = [""] * len(columns_spec)
        template_row[0] = spec_doc["supported_upload_modes"]["single_first_column_mode"]["single_cell_skeleton_template"]
        writer.writerow(template_row)

    return spec_doc


# ---------------------------------------------------------------------------
# Strict Integrity & Critique-Elimination Verifier
# ---------------------------------------------------------------------------
_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")
_FORBIDDEN_MODEL_RE = re.compile(r"\b(?:claude-[a-z0-9.\-]+|elevenlabs-[a-z0-9.\-]+|gpt-[0-9][a-z0-9.\-]*|glm-[0-9][a-z0-9.\-]*)\b", re.IGNORECASE)


def verify_dag(fields: list[dict[str, Any]]) -> dict[str, Any]:
    active = [f for f in fields if f.get("is_active", True)]
    ids = [f["field_id"] for f in active]
    id_set = set(ids)
    by_id = {f["field_id"]: f for f in active}
    by_name = {f["field_name"]: f["field_id"] for f in active}
    dupes = [k for k, v in Counter(ids).items() if v > 1]

    missing_deps: list[dict[str, str]] = []
    indegree = {fid: 0 for fid in id_set}
    adj: dict[str, list[str]] = defaultdict(list)

    for f in active:
        fid = f["field_id"]
        for dep in f.get("depends_on") or []:
            if dep not in id_set:
                missing_deps.append({"field_id": fid, "missing_dep": dep})
            else:
                adj[dep].append(fid)
                indegree[fid] += 1

    q = deque([fid for fid, deg in indegree.items() if deg == 0])
    visited = 0
    while q:
        node = q.popleft()
        visited += 1
        for nxt in adj[node]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                q.append(nxt)

    cycle_count = len(id_set) - visited
    no_val = sum(1 for f in active if not f.get("validation_rule_ids"))
    no_hf = sum(1 for f in active if not f.get("hard_fail_rule_ids"))
    json_no_schema = sum(1 for f in active if f.get("output_type") == "json" and not f.get("json_schema"))

    # Audit 1: ZERO hardcoded model_id keys or concrete vendor model strings in fields or council presets
    hardcoded_model_violations: list[str] = []
    for f in fields:
        ec = f.get("execution_config") or {}
        if "model_id" in ec:
            hardcoded_model_violations.append(f"{f['field_id']}:execution_config.model_id")
        blob = json.dumps(f, ensure_ascii=False)
        for m in _FORBIDDEN_MODEL_RE.findall(blob):
            hardcoded_model_violations.append(f"{f['field_id']}:concrete_model:{m}")
    for pname, preset in COUNCIL_MIX_PRESETS.items():
        pblob = json.dumps(preset, ensure_ascii=False)
        if '"model_id"' in pblob or '"synthesis_model"' in pblob:
            hardcoded_model_violations.append(f"council_preset:{pname}:concrete_key")
        for m in _FORBIDDEN_MODEL_RE.findall(pblob):
            hardcoded_model_violations.append(f"council_preset:{pname}:concrete_model:{m}")

    # Audit 2: ZERO undeclared {{...}} dependencies in active dynamic_prompt
    undeclared_prompt_deps: list[dict[str, str]] = []
    for f in active:
        fid = f["field_id"]
        deps = set(f.get("depends_on") or [])
        dp = str(f.get("dynamic_prompt") or "")
        for tok in _PLACEHOLDER_RE.findall(dp):
            if tok.startswith("row."):
                parts = tok.split(".")
                ref_id = parts[1] if len(parts) >= 2 else ""
                if ref_id not in deps:
                    undeclared_prompt_deps.append({"field_id": fid, "token": tok, "reason": "row_ref_not_in_depends_on"})
            elif tok in ALLOWED_WAVE0_SLOTS:
                continue
            elif tok in by_name:
                ref_id = by_name[tok]
                if ref_id != fid and ref_id not in deps:
                    undeclared_prompt_deps.append({"field_id": fid, "token": tok, "reason": f"field_{ref_id}_not_in_depends_on"})
            else:
                undeclared_prompt_deps.append({"field_id": fid, "token": tok, "reason": "unknown_slot"})

    # Audit 3: ZERO self-referential L1 slots (L1-000..L1-905 must not cite dynamic_site_dna_and_prompt_adapter)
    self_ref_l1_violations: list[str] = []
    for f in active:
        fid = f["field_id"]
        if fid in PRE_SITE_DNA_L1_IDS:
            si_skel = (f.get("system_instruction") or {}).get("dynamic_context_skeleton") or {}
            if "dynamic_site_dna_and_prompt_adapter" in json.dumps(si_skel):
                self_ref_l1_violations.append(f"{fid}:si_cites_L1-905")
            if fid == "L1-000" and list(si_skel.keys()) != ["excel_base_brief"]:
                self_ref_l1_violations.append(f"L1-000:extra_skeleton_keys:{list(si_skel.keys())}")
            if "dynamic_site_dna_and_prompt_adapter" in str(f.get("dynamic_prompt") or ""):
                self_ref_l1_violations.append(f"{fid}:dp_cites_L1-905")

    # Audit 4: ZERO local-service / local_service bias across all fields
    local_service_bias_hits: list[str] = []
    for f in active:
        blob = json.dumps(f, ensure_ascii=False).lower()
        if "local-service" in blob or "local_service" in blob:
            local_service_bias_hits.append(f["field_id"])

    # Audit 5: Closed DAG per content type template
    template_dep_errors: list[str] = []
    for ct in ALL_CONTENT_TYPES:
        ct_ids = {f["field_id"] for f in active if ct in (f.get("content_types") or ALL_CONTENT_TYPES)}
        for fid in ct_ids:
            for dep in by_id[fid].get("depends_on") or []:
                if dep not in ct_ids:
                    template_dep_errors.append(f"{ct}:{fid}->{dep}")

    # Audit 6: Full Draft 2020-12 schema coverage across all 60 active columns
    json_schema_violations: list[str] = []
    value_schema_violations: list[str] = []
    active_json_count = 0
    active_scalar_count = 0
    for f in active:
        fid = f["field_id"]
        vjs = f.get("value_json_schema")
        oc = f.get("output_contract") or {}
        if not isinstance(vjs, dict) or vjs.get("$schema") != DRAFT_2020_12_META_SCHEMA or not vjs.get("$id"):
            value_schema_violations.append(f"{fid}:missing_or_invalid_value_json_schema")
        if oc.get("value_json_schema") != vjs:
            value_schema_violations.append(f"{fid}:output_contract_value_schema_mismatch")
        if f.get("output_type") == "json":
            active_json_count += 1
            js = f.get("json_schema")
            if (
                not isinstance(js, dict)
                or js.get("$schema") != DRAFT_2020_12_META_SCHEMA
                or not js.get("$id")
                or not js.get("title")
                or not js.get("description")
                or not js.get("required")
                or not js.get("properties")
            ):
                json_schema_violations.append(f"{fid}:incomplete_draft2020_json_schema")
        else:
            active_scalar_count += 1
            if f.get("json_schema") is not None or oc.get("json_schema") is not None:
                json_schema_violations.append(f"{fid}:scalar_must_keep_json_schema_none")

    # Audit 7: All 60 active columns carry embedded contracts (input_contract, contract_output_schema, insufficient_input_template)
    missing_contracts: list[str] = []
    for f in active:
        fid = f["field_id"]
        ic = f.get("input_contract")
        oc = f.get("output_contract") or {}
        tpl = f.get("insufficient_input_template")
        if (
            not isinstance(ic, dict)
            or not isinstance(ic.get("reads"), list)
            or not isinstance(oc.get("contract_output_schema"), dict)
            or not isinstance(tpl, dict)
            or tpl.get("status") != "INSUFFICIENT_INPUT"
        ):
            missing_contracts.append(fid)

    all_ok = (
        len(active) == 60
        and len(fields) == 236
        and not dupes
        and not missing_deps
        and cycle_count == 0
        and no_val == 0
        and no_hf == 0
        and json_no_schema == 0
        and not hardcoded_model_violations
        and not undeclared_prompt_deps
        and not self_ref_l1_violations
        and not local_service_bias_hits
        and not template_dep_errors
        and not json_schema_violations
        and not value_schema_violations
        and not missing_contracts
    )

    return {
        "architecture_version": "4.8",
        "total_fields_including_retired": len(fields),
        "active_fields": len(active),
        "active_json_fields": active_json_count,
        "active_scalar_fields": active_scalar_count,
        "retired_fields": len(fields) - len(active),
        "duplicate_active_ids": dupes,
        "missing_dependencies": missing_deps,
        "cycle_field_count": cycle_count,
        "missing_validation_rule_ids": no_val,
        "missing_hard_fail_rule_ids": no_hf,
        "json_without_schema": json_no_schema,
        "json_schema_violations": json_schema_violations,
        "value_schema_violations": value_schema_violations,
        "hardcoded_model_id_violations": hardcoded_model_violations,
        "undeclared_prompt_dependencies": undeclared_prompt_deps,
        "self_referential_l1_violations": self_ref_l1_violations,
        "subject_bias_hits": local_service_bias_hits,
        "template_dependency_errors": template_dep_errors,
        "missing_contracts": missing_contracts,
        "columns_with_contracts": len(active) - len(missing_contracts),
        "by_level": dict(sorted(Counter(f["waterfall_level"] for f in active).items())),
        "by_section": dict(Counter(f["section"] for f in active)),
        "by_capability_tier": dict(Counter((f.get("execution_config") or {}).get("capability_tier") for f in active)),
        "status": "OK" if all_ok else "FAIL",
    }


def build_templates(active_fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def ids_for(ct: str) -> list[str]:
        return [
            f["field_id"]
            for f in active_fields
            if ct in (f.get("content_types") or ALL_CONTENT_TYPES)
        ]

    return [
        {
            "template_key": "landing_page_sales",
            "template_name": "Landing Pages That Sell (CRO + Agentic Commerce)",
            "description": "High-converting sales landing pages with 3-second confidence hero, offer stack, objection-snapping microcopy, narrative gallery, VSL video + Fish Audio voiceover, and agentic feed specs.",
            "target_word_count": "2500-4500",
            "default_field_ids": ids_for("landing_page_sales"),
        },
        {
            "template_key": "main_service_page",
            "template_name": "Main Service Pages (Entity Authority + Consultative Conversion)",
            "description": "Authority service hub pages combining entity relevance, E-E-A-T proof, human UX FAQs, internal linking, explainer video + Fish Audio voiceover, and active 2026 JSON-LD entity graph.",
            "target_word_count": "3000-5500",
            "default_field_ids": ids_for("main_service_page"),
        },
        {
            "template_key": "informational_blog",
            "template_name": "Informational / Long-Form Pro Human Blog",
            "description": "Deep 4,000-8,000 word multipart editorial guides with query fan-out lattice, custom editorial illustrations, infographics, deep page-grounded FAQs, internal linking, and companion video + Fish Audio voiceover.",
            "target_word_count": "4000-8000",
            "default_field_ids": ids_for("informational_blog"),
        },
        {
            "template_key": "technical_deep_dive",
            "template_name": "Technical Documentation & Engineering Guide",
            "description": "Authoritative technical guides with architecture specs, SSR/CWV/schema compliance checks, diagrams, troubleshooting FAQs, walkthrough video + Fish Audio voiceover, and zero fluff.",
            "target_word_count": "3500-7000",
            "default_field_ids": ids_for("technical_deep_dive"),
        },
    ]


def build_7stage_orchestrator_spec(active_fields: list[dict[str, Any]]) -> dict[str, Any]:
    stages = [
        (1, "L1_Inputs_and_Content_Profile", "Deterministic intake normalization (L1-000..L1-902), LLM Site-DNA adapter (L1-905), and audience/persona profile (L1-005)"),
        (2, "L2_Strategy_GEO_and_Research", "Search intent JSON enum, entity/competitor gap map, GSC GenAI metrics, query fan-out lattice, Discover check, and device-segmented CRO baseline"),
        (3, "L3_Planning_Outline_and_Offer", "Multipart outline, part-by-part blueprint, internal link graph, 3-second confidence hero, and conversion offer stack"),
        (4, "L4_Pro_Human_Longform_and_Schema", "SEO metadata/slug, Parts 01-06 long-form prose, 10-15 grounded human UX FAQs, microcopy, deterministic rhythm check, 2026 JSON-LD & agentic feed attrs"),
        (5, "L5_Media_Images_Video_and_Voice", "Art direction, hero/illustration/infographic/PDP/thumbnail image tiers, video storyboard & AI prompts, Fish Audio SSML voiceover & prosody, audio mix, captions, and 9:16 cutdowns"),
        (6, "L6_Audit_SSR_CWV_and_Governance", "Deterministic SSR HTML parity, p75 CWV & Web Pixel checks, PMax governance, editorial/factual judge, unified publish manifest, and multimodal render queue"),
        (7, "L7_Expansion_and_Repurposing", "Omnichannel distribution pack, topic-cluster spoke plan, freshness/decay schedule, and Langfuse/CRO experiment plan"),
    ]
    return {
        "architecture_version": "4.8",
        "orchestrator": "thin_7stage_runner",
        "compatible_engines": ["langgraph", "langflow_v2"],
        "design_rule": "Never embed column prompts or concrete model IDs inside Langflow nodes. Each of the 7 Langflow/LangGraph stages executes its lean v3 column pack (60 active columns total) resolving abstract capability_tier / render_tier via external model_routing_config_v2.json.",
        "stages": [
            {
                "stage_level": lvl,
                "node_name": name,
                "description": desc,
                "field_count": sum(1 for f in active_fields if f["waterfall_level"] == lvl),
                "execution_mode": "parallel_pack_with_topological_deps",
            }
            for lvl, name, desc in stages
        ],
    }


def _rewrite_contract_prompt_tokens(text: str, known_ids: set[str], fid: str) -> str:
    """Rewrite ``{{<fid>.<field>}}`` contract tokens into ``{{row.<fid>.<field>}}``."""
    def _replace(match: re.Match[str]) -> str:
        ref = match.group(1).strip()
        if not ref:
            raise ValueError(f"{fid}: empty {{}} token in contract dynamic_prompt")
        if ref.startswith("row."):
            return "{{" + ref + "}}"
        root, sep, path = ref.partition(".")
        if not sep or not path or "" in path.split("."):
            raise ValueError(f"{fid}: contract token {ref!r} must be <root>.<field>")
        if root in _CONTRACT_BRIEF_ROOTS:
            return "{{" + ref + "}}"
        if root not in known_ids:
            raise ValueError(f"{fid}: contract token {ref!r} names unknown field_id {root!r}")
        return "{{row." + ref + "}}"

    return _CONTRACT_TOKEN_RE.sub(_replace, text)


def attach_column_contracts(
    fields: list[dict[str, Any]],
    contracts_dir: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Embed the 60 column contracts onto active fields while keeping legacy runtime fields intact."""
    cdir = Path(contracts_dir) if contracts_dir is not None else CONTRACTS_DIR
    contracts = enforcer.load_column_contracts(cdir)
    active_ids = {f["field_id"] for f in fields if f.get("is_active", True)}
    known_ids = active_ids | set(contracts.keys())

    for f in fields:
        if not f.get("is_active", True):
            continue
        fid = f["field_id"]
        if fid not in contracts:
            raise KeyError(f"Missing column contract for active field {fid} in {cdir}")
        contract = contracts[fid]
        version = str(contract.get("contract_version") or "1.0")
        reads = copy.deepcopy(contract.get("reads") or [])
        output_schema = copy.deepcopy(contract["output_schema"])
        insufficient_tpl = enforcer.build_insufficient_input_template(output_schema)
        rewritten_dp = _rewrite_contract_prompt_tokens(str(contract.get("dynamic_prompt") or ""), known_ids, fid)

        f["input_contract"] = {
            "reads": copy.deepcopy(reads),
            "contract_version": version,
        }
        f["insufficient_input_template"] = copy.deepcopy(insufficient_tpl)

        oc = f.setdefault("output_contract", {})
        oc["contract_version"] = version
        oc["contract_output_schema"] = copy.deepcopy(output_schema)
        oc["on_missing_input"] = str(contract.get("on_missing_input") or "")
        oc["insufficient_input_template"] = copy.deepcopy(insufficient_tpl)

        meta: dict[str, Any] = {
            "contract_version": version,
            "purpose": str(contract.get("purpose") or ""),
            "on_missing_input": str(contract.get("on_missing_input") or ""),
            "system_instruction": copy.deepcopy(contract.get("system_instruction") or {}),
            "dynamic_prompt": rewritten_dp,
        }
        if "execution" in contract:
            meta["execution"] = contract["execution"]
        f["contract_metadata"] = meta
    return fields


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Enterprise Waterfall v2 artifacts with embedded 60-column contracts.")
    parser.add_argument("--output-dir", default=str(OUT_DIR), help="Target directory for generated JSON/CSV artifacts.")
    parser.add_argument("--contracts-dir", default=str(CONTRACTS_DIR), help="Directory containing L1.json..L7.json contracts.")
    args = parser.parse_args(argv)

    target_dir = Path(args.output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    raw_fields = json.load(SOURCE_LIBRARY.open("r", encoding="utf-8"))
    active_v3 = build_active_v3_fields()
    active_ids = {f["field_id"] for f in active_v3}

    retired_v1 = [
        retire_legacy_v1_field(f)
        for f in raw_fields
        if f["field_id"] not in active_ids
    ]

    # v4.8 audit-clean column gates, B2/B4/B6 enrichment, and A2/A3 vendor-name scrub on emitted fields
    import re as _re_v48
    _MODEL_ID_RE = _re_v48.compile(
        r"wan2\.7-image-pro|qwen-image-3\.0-pro|wan3\.0-video|happyhorse-1\.1(?:-[a-z0-9]+)?|"
        r"(?:fish-audio-)?s2\.1-pro|(?:fish-audio-)?drama-3|qwen-audio-3\.0-tts-plus|qwen3-tts-flash"
    )
    def _scrub_v48(s: str) -> str:
        t = s.replace("Primary Fish Audio TTS engine (s2.1-pro).", "Primary TTS engine, resolved from external_runtime_routing_config.tiers.tts_tier.render_model.")
        t = t.replace("Fallback Fish Audio expressive engine (drama-3).", "Fallback TTS engine, resolved from external_runtime_routing_config.tiers.tts_tier.fallback_render_model.")
        t = _re_v48.sub(r"\s*\((?:incl\. )?[^()]*?(?:s2\.1-pro|drama-3)[^()]*\)", "", t)
        t = _re_v48.sub(r"Fish Audio human-natural TTS", "Human-natural TTS", t)
        t = _re_v48.sub(r"Fish Audio(?: TTS)?", "TTS", t)
        t = _re_v48.sub(r"Wan/Qwen image", "image", t)
        t = _re_v48.sub(r"Wan/HappyHorse video", "video", t)
        t = _MODEL_ID_RE.sub("the routed engine", t)
        return _re_v48.sub(r"\bTTS TTS\b", "TTS", t)

    def _walk_scrub_v48(node):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if isinstance(v, str):
                    node[k] = _scrub_v48(v)
                else:
                    _walk_scrub_v48(v)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if isinstance(v, str):
                    node[i] = _scrub_v48(v)
                else:
                    _walk_scrub_v48(v)

    def _add_must_do(col_obj, line):
        md = col_obj["system_instruction"].setdefault("must_do", [])
        if line not in md:
            md.append(line)

    def _add_schema_prop(col_obj, prop_name, prop_spec, required=False):
        for skey in ("json_schema", "value_json_schema"):
            sch = col_obj.get(skey)
            if isinstance(sch, dict) and isinstance(sch.get("properties"), dict):
                sch["properties"].setdefault(prop_name, dict(prop_spec))
                if required and isinstance(sch.get("required"), list) and prop_name not in sch["required"]:
                    sch["required"].append(prop_name)
        oc = col_obj.get("output_contract")
        if isinstance(oc, dict):
            for skey in ("json_schema", "value_json_schema"):
                sch = oc.get(skey)
                if isinstance(sch, dict) and isinstance(sch.get("properties"), dict):
                    sch["properties"].setdefault(prop_name, dict(prop_spec))
                    if required and isinstance(sch.get("required"), list) and prop_name not in sch["required"]:
                        sch["required"].append(prop_name)

    _a_map = {f["field_id"]: f for f in active_v3}
    # L1-000 gates
    if "L1-000" in _a_map:
        _base = _a_map["L1-000"]
        _add_must_do(_base, "Parse an optional first_party_evidence block and the research_brief_path / research_brief_sha256 fields. Pass them through unchanged; never fill them in.")
        _add_schema_prop(_base, "first_party_evidence", {"type": ["array", "object", "null"], "description": "Evidence supplied by the business."})
        _add_schema_prop(_base, "research_brief_path", {"type": ["string", "null"]})
        _add_schema_prop(_base, "research_brief_sha256", {"type": ["string", "null"]})
    # L4-904 first_party_evidence gate
    if "L4-904" in _a_map:
        _add_must_do(_a_map["L4-904"], "Use only the row's first_party_evidence for proof, cases, numbers and credentials. When it is empty, output exactly INSUFFICIENT_EVIDENCE and nothing else.")
    # Research brief consumers
    for _rfid in ("L2-101", "L2-102", "L2-901", "L2-902", "L3-901", "L3-902"):
        if _rfid in _a_map:
            _add_must_do(_a_map[_rfid], "Read the row's research_brief. Use only data it contains; where it lists an input under missing_data, output INSUFFICIENT_DATA: <reason> for that part. Never estimate search data.")
    # L6-501 gate
    if "L6-501" in _a_map:
        _add_must_do(_a_map["L6-501"], "Fail the row when a research column returned INSUFFICIENT_DATA or L4-904 returned INSUFFICIENT_EVIDENCE, and name the missing input.")
    # L6-502 Open Graph / X card + human_review gate (B4 + gate)
    if "L6-502" in _a_map:
        _m = _a_map["L6-502"]
        _add_must_do(_m, "Emit Open Graph (og:title, og:description, og:type, og:url, og:image) and X card tags, derived deterministically from L4-301, L4-302, L4-303 and L5-902. No model call.")
        _add_must_do(_m, "Set publish_status to AWAITING_HUMAN_REVIEW. Mark a row publish-ready only when human_review.approved_by and human_review.approved_at are present.")
        _add_schema_prop(_m, "open_graph", {"type": "object", "description": "og:title, og:description, og:type, og:url, og:image."})
        _add_schema_prop(_m, "x_card", {"type": "object", "description": "twitter:card, twitter:title, twitter:description, twitter:image."})
        _add_schema_prop(_m, "publish_status", {"type": "string", "enum": ["AWAITING_HUMAN_REVIEW", "APPROVED_FOR_PUBLISH", "BLOCKED"]}, required=True)
        _add_schema_prop(_m, "human_review", {"type": ["object", "null"], "description": "approved_by, approved_at, notes."})
    # L4-910 evidence-based author_bio (B4)
    if "L4-910" in _a_map:
        _g = _a_map["L4-910"]
        _add_must_do(_g, "Emit a Person or Organization author node carrying author_bio, built only from the row's first_party_evidence. When no author evidence is supplied, omit the node; never invent an author.")
        _add_schema_prop(_g, "author_bio", {"type": ["string", "null"], "description": "Verifiable author bio from first-party evidence, or null."})
    # L6-515 optional_inputs L5-905 (B2)
    if "L6-515" in _a_map and "L5-905" in _a_map:
        _q = _a_map["L6-515"]
        _q["optional_inputs"] = [{"field_id": "L5-905", "when_content_types": _a_map["L5-905"]["content_types"], "note": "Commercial-only gallery prompts. Read when present; never required."}]
        _add_must_do(_q, "Include L5-905 gallery prompts in the queue when the row's content type produces them; their absence on editorial and technical archetypes is not an error.")

    # Scrub vendor/model names across all active column strings
    _walk_scrub_v48(active_v3)

    # B6: Curated semantic replacement_status on all 176 retired columns
    _STOP_B6 = {"section", "block", "copy", "plan", "pack", "report", "options", "source", "notes", "note", "label", "map", "summary", "lines", "text", "the", "and", "for", "json", "markdown", "list", "brief", "items"}
    _override_b6 = {
        "og_title": "covered_by:L6-502",
        "og_description": "covered_by:L6-502",
        "x_title": "covered_by:L6-502",
        "x_description": "covered_by:L6-502",
        "author_bio_block": "covered_by:L4-910",
        "faq_schema_source": "covered_by:L4-907,L4-910",
        "review_schema_source": "covered_by:L4-910",
        "service_schema_source": "covered_by:L4-910",
        "meta_title": "covered_by:L4-301",
        "meta_description": "covered_by:L4-302",
        "slug": "covered_by:L4-303",
        "body_content": "covered_by:L4-901,L4-902,L4-903,L4-904,L4-905,L4-906",
        # Curated semantic fixes for misclassified 'dropped' -> real active v4.8 columns
        "price_positioning": "covered_by:L3-905,L4-904",
        "question_clusters": "covered_by:L2-902",
        "competitive_message_map": "covered_by:L2-102",
        "heading_plan": "covered_by:L3-901",
        "repurposing_plan": "covered_by:L7-601,L5-914",
        "problem_summary_section": "covered_by:L4-901,L4-902",
        "why_choose_us_section": "covered_by:L3-904,L3-905,L4-904",
        "closing_section": "covered_by:L4-906",
        "benefits_grid": "covered_by:L3-905,L4-901",
        "booking_steps": "covered_by:L4-903,L4-906",
        "disclaimer_block": "covered_by:L4-910,L6-501",
        "accessibility_report": "covered_by:L6-501,L6-901",
        # Curated semantic fixes for misclassified 'stage_level_only' -> exact active v4.8 columns
        "content_outline": "covered_by:L3-901",
        "section_word_budgets": "covered_by:L3-901",
        "schema_blueprint": "covered_by:L4-910",
        "schema_field_map": "covered_by:L4-910",
        "schema_markup": "covered_by:L4-910",
        "internal_link_targets": "covered_by:L3-903",
        "faq_candidates": "covered_by:L2-902,L4-907",
        "faq_intro": "covered_by:L4-907",
        "hero_intro": "covered_by:L3-904,L4-901",
        "call_to_action": "covered_by:L3-904,L4-906,L4-908",
        "service_process_plan": "covered_by:L3-902",
        "service_process_section": "covered_by:L4-903",
        "proof_gap_analysis": "covered_by:L2-102,L4-904",
        "offer_differentiators": "covered_by:L3-905",
        "conversion_barriers": "covered_by:L2-102,L4-908",
        "pricing_expectations": "covered_by:L3-905,L4-904",
        "conversion_test_hypotheses": "covered_by:L7-612",
        "experiment_seed_pack": "covered_by:L7-612",
        "experiment_backlog": "covered_by:L7-612",
        "hero_image_prompts": "covered_by:L5-902",
        "supporting_image_prompts": "covered_by:L5-903,L5-904",
        "short_video_script": "covered_by:L5-910,L5-914",
        "reel_hook_lines": "covered_by:L5-914",
        "carousel_slide_copy": "covered_by:L7-601",
        "social_excerpt": "covered_by:L7-601",
        "image_asset_manifest": "covered_by:L6-515",
        "video_asset_manifest": "covered_by:L6-515",
        "factual_risk_report": "covered_by:L6-501",
        "schema_validation_report": "covered_by:L6-501,L4-910",
        "cms_field_map": "covered_by:L6-502",
        "blog_support_plan": "covered_by:L7-604",
        "faq_support_plan": "covered_by:L7-604,L4-907",
        "approval_matrix": "covered_by:L6-502",
        # Genuinely retired legacy local-service / unused channel items honestly marked 'dropped'
        "neighborhood_variant_pack": "dropped",
        "city_variant_pack": "dropped",
        "gmb_post_copy": "dropped",
        "map_embed_note": "dropped",
        "emergency_section": "dropped",
        "emergency_callout_banner": "dropped",
        "service_radius": "dropped",
        "service_area_insights": "dropped",
        "service_area_plan": "dropped",
        "service_area_section": "dropped",
        "local_serp_features": "dropped",
        "local_case_study": "dropped",
        "phone_script_snippet": "dropped",
        "sms_followup_copy": "dropped",
        "push_notification_copy": "dropped",
        "appointment_expectations": "dropped",
        "financing_options_block": "dropped",
        "maintenance_plan_block": "dropped",
        "aftercare_section": "dropped",
        "availability_block": "dropped",
        "email_preview_lines": "dropped",
        "remarketing_copy": "dropped",
        "referral_program_copy": "dropped",
        "lead_magnet_copy": "dropped",
        "seasonal_campaign_copy": "dropped",
        "seasonality_notes": "dropped",
        "localization_pack": "dropped",
    }
    _active_text = {
        f: (c["field_name"] + " " + json.dumps(c["system_instruction"].get("objective", "")) + " " + " ".join((c.get("json_schema") or {}).get("properties", {}).keys())).lower()
        for f, c in _a_map.items()
    }
    for _r in retired_v1:
        _rname = _r["field_name"]
        if _rname in _override_b6:
            _r["replacement_status"] = _override_b6[_rname]
            continue
        _toks = [t for t in _rname.lower().split("_") if t not in _STOP_B6 and len(t) > 2]
        _claimed = set(_re_v48.findall(r"L\d-\d{3}", _r.get("replaced_by", "")))
        for _mm in _re_v48.finditer(r"(L\d)-(\d{3})\.\.(?:L\d-)?(\d{3})", _r.get("replaced_by", "")):
            _claimed |= {f"{_mm.group(1)}-{i:03d}" for i in range(int(_mm.group(2)), int(_mm.group(3)) + 1)}
        _full = sorted([f for f, t in _active_text.items() if _toks and all(tok in t for tok in _toks)], key=lambda f: (f not in _claimed, f))
        _anywhere = any(tok in t for t in _active_text.values() for tok in _toks)
        if _full:
            _r["replacement_status"] = "covered_by:" + ",".join(_full[:3])
        elif _toks and not _anywhere:
            _r["replacement_status"] = "dropped"
        else:
            _r["replacement_status"] = "stage_level_only:" + _r.get("replaced_by", "")

    all_fields = inject_left_to_right_row_refs(active_v3 + retired_v1)
    attach_column_contracts(all_fields, Path(args.contracts_dir))
    active_fields = [f for f in all_fields if f.get("is_active", True)]

    report = verify_dag(all_fields)
    templates = build_templates(active_fields)
    orchestrator_spec = build_7stage_orchestrator_spec(active_fields)
    excel_spec = build_excel_intake_templates(active_fields, target_dir)
    report["excel_master_template_columns"] = excel_spec["total_columns_left_to_right"]

    (target_dir / "field_library_v2.json").write_text(json.dumps(all_fields, indent=2, ensure_ascii=False), encoding="utf-8")
    (target_dir / "content_type_templates_v2.json").write_text(json.dumps(templates, indent=2, ensure_ascii=False), encoding="utf-8")
    (target_dir / "validation_rules_registry_v2.json").write_text(json.dumps(VALIDATION_RULES, indent=2, ensure_ascii=False), encoding="utf-8")
    _mrc_out = dict(MODEL_ROUTING_CONFIG)
    _existing_mrc_path = target_dir / "model_routing_config_v2.json"
    if _existing_mrc_path.exists():
        try:
            _prev_mrc = json.loads(_existing_mrc_path.read_text(encoding="utf-8"))
            if isinstance(_prev_mrc.get("render_engines"), dict) and _prev_mrc["render_engines"]:
                _mrc_out["render_engines"] = _prev_mrc["render_engines"]
        except (OSError, ValueError):
            pass
    _existing_mrc_path.write_text(json.dumps(_mrc_out, indent=2, ensure_ascii=False), encoding="utf-8")
    (target_dir / "thin_7stage_orchestrator_spec.json").write_text(json.dumps(orchestrator_spec, indent=2, ensure_ascii=False), encoding="utf-8")
    (target_dir / "integrity_report_v2.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
