#!/usr/bin/env python3
"""Patch + strict Draft 2020-12 & 60-node Kahn DAG validator for Enterprise Waterfall v4.8.17.

Applies all 33 targeted v4.8.17 specification and contract fixes idempotently:
  1. Root `spec_json_schema`: wires root `properties` (`columns`, `retired_columns`,
     `content_type_templates`, `validation_rules_registry`) directly to `$defs` and adds
     `is_active` + `inactive_reason` to `ValidationRuleSpec`.
  2. `L4-910` Entity `@graph`: wires `L1-000.first_party_evidence`, `L1-007.value`,
     `L1-901.value`, `L1-903.value`, and `research_brief.own.ranking_url`; expands `@type`
     and `node_type` to the 11-type active 2026 allowlist (`Organization`, `Person`,
     `Product`, `Offer`, `Service`, `LocalBusiness`, `BreadcrumbList`, `Event`,
     `VideoObject`, `WebPage`, `Article`) and unlocks grounded `author_bio`.
  3. `L6-901` SSR Parity: aligns schema & rules with deterministic `python_stdlib_ssr_builder`
     (`rendered_html_available: true`, `ssr_token_coverage >= 0.90` for `VAL_SSR_PARITY_90`).
  4. `L6-502` & `L6-515` (`defer_media`): wires `L1-901.value` + `L1-007.value` into `L6-502`,
     adds `APPROVED_FOR_PUBLISH` / `DEFERRED_TO_PHASE_2` / `DEFERRED_TO_LATER_STAGE`, and
     makes `L5-902.items` optional during Phase 1 `defer_media=true`.
  5. `L1-902` Update Catalogue: aligns with deterministic
     `docs/industry_updates_2025_2026/updates_catalog.json` (+/-7d) lookup.
  6. `L4-911`, `L5-902`, `L5-905` Dimensions: adds explicit `width` / `height` (`>= 500` px
     floor, `1024+` px target) matching `VAL_IMAGE_500_FLOOR`.
  7. Phase 2 Video & Audio (`L5-908..L5-913`): `[4, 8, 12]`s scene durations, integer
     `continuity_seed` + `prompt`, `<break time="350ms"/>` + inline prosody tags, bounded
     `fish_audio_parameters`, `-14.0 LUFS` / `-1.5 dBTP` / `-15.0 dB` fields, and
     `L5-908`-anchored monotonic SRT cues (`L5-913`).
  8. Render Engines, Excel & Governance: binds `alibaba` / `happyhorse` providers on all 8
     image/video engines, documents `cell_unwraps_envelope_value`, switches council env vars
     to vendor-neutral `COUNCIL_MODEL_SLOT_1_REASONING`..`COUNCIL_MODEL_SLOT_5_EXTRACTOR`,
     parameterizes `${GCP_PROJECT}`, aligns `health-15m` to `/v2/provider-circuit-status`,
     and recomputes refs (`267` `row.*` tokens, `299` `input_contract.reads`).
"""

from __future__ import annotations

import argparse
import collections
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
REPO_ROOT = APP_ROOT.parents[1]
EDIR = APP_ROOT / "data" / "imports" / "enterprise_v2"
DEFAULT_CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import contract_runtime_enforcer as enforcer  # noqa: E402

ACTIVE_2026_SCHEMA_TYPES = [
    "Organization",
    "Person",
    "Product",
    "Offer",
    "Service",
    "LocalBusiness",
    "BreadcrumbList",
    "Event",
    "VideoObject",
    "WebPage",
    "Article",
]

VENDOR_NEUTRAL_COUNCIL_ENV_SLOTS = [
    "COUNCIL_MODEL_SLOT_1_REASONING",
    "COUNCIL_MODEL_SLOT_2_WRITER",
    "COUNCIL_MODEL_SLOT_3_JUDGE",
    "COUNCIL_MODEL_SLOT_4_QWEN",
    "COUNCIL_MODEL_SLOT_5_EXTRACTOR",
]

ALIBABA_RENDER_ENGINES = {
    "wan2.7-image-pro",
    "qwen-image-3.0-pro",
    "wan2.7-image",
    "z-image-turbo",
    "wan3.0-video",
}
HAPPYHORSE_RENDER_ENGINES = {
    "happyhorse-1.1-i2v",
    "happyhorse-1.1-r2v",
    "happyhorse-1.1-t2v",
}

_ROW_FULL_TOKEN_RE = re.compile(r"\{\{\s*row\.(L\d-\d{3}\.[A-Za-z0-9_.\-]+)\s*\}\}")
_ROW_COL_TOKEN_RE = re.compile(r"\{\{\s*row\.(L\d-\d{3})\b")
_CONTRACT_TOKEN_RE = re.compile(r"\{\{\s*(L\d-\d{3})\.([A-Za-z0-9_.\-]+)\s*\}\}")


def _set_if_diff(container: dict[str, Any], key: str, value: Any, label: str, changes: list[str]) -> None:
    if container.get(key) != value:
        container[key] = copy.deepcopy(value)
        changes.append(label)


def _column_contract_patches() -> dict[str, dict[str, Any]]:
    """Canonical v4.8.17 column contract specifications shared between stage JSONs and full spec."""
    l4_910_graph_item_props: dict[str, Any] = {
        "@type": {"type": "string", "enum": list(ACTIVE_2026_SCHEMA_TYPES)},
        "@id": {"type": "string"},
        "url": {"type": "string"},
        "name": {"type": "string"},
        "headline": {"type": "string"},
        "identifier": {"type": "string"},
        "description": {"type": "string"},
        "about": {"type": "string"},
        "articleSection": {"type": "string"},
        "contentLocation": {"type": "string"},
        "inLanguage": {"type": "string"},
        "areaServed": {"type": "string"},
        "serviceType": {"type": "string"},
        "isPartOf": {"type": "string"},
        "mainEntityOfPage": {"type": "string"},
        "publisher": {"type": "string"},
        "author": {"type": "string"},
        "provider": {"type": "string"},
        "brand": {"type": "string"},
        "jobTitle": {"type": "string"},
        "priceCurrency": {"type": "string"},
        "availability": {"type": "string"},
        "uploadDate": {"type": "string"},
        "thumbnailUrl": {"type": "string"},
        "contentUrl": {"type": "string"},
        "startDate": {"type": "string"},
        "location": {"type": "string"},
        "sameAs": {"type": "array", "items": {"type": "string"}},
        "knowsAbout": {"type": "array", "items": {"type": "string"}},
        "citation": {"type": "array", "items": {"type": "string"}},
        "itemListElement": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["@type", "position", "name", "item"],
                "properties": {
                    "@type": {"type": "string", "enum": ["ListItem"]},
                    "position": {"type": "integer", "minimum": 1},
                    "name": {"type": "string"},
                    "item": {"type": "string"},
                },
            },
        },
    }

    return {
        "L1-902": {
            "purpose": (
                "Tag whether the analysis date overlaps a search-engine ranking rollout using the bundled "
                "deterministic docs/industry_updates_2025_2026/updates_catalog.json (+/-7d) window."
            ),
            "reads": [
                {
                    "ref": "research_brief.generated_at",
                    "required": False,
                    "why": "optional brief generation timestamp; falls back to runtime analysis_date with bundled updates_catalog.json",
                }
            ],
            "on_missing_input": (
                "When the bundled docs/industry_updates_2025_2026/updates_catalog.json catalogue is loaded, evaluate "
                "the +/-7 day overlap window against research_brief.generated_at (or runtime analysis_date when the "
                "brief timestamp is absent) and return status OK with catalogue_available true and window_days 7. "
                "Return status INSUFFICIENT_INPUT only when neither analysis_date nor updates_catalog.json is available."
            ),
            "system_instruction": {
                "role": "You tag whether an analysis date overlaps a search-engine ranking rollout using the deterministic updates_catalog.json (+/-7d) window.",
                "rules": [
                    "Resolve analysis_date in YYYY-MM-DD UTC from research_brief.generated_at when present, or the runtime analysis_date otherwise.",
                    "Match analysis_date deterministically against docs/industry_updates_2025_2026/updates_catalog.json using a +/-7 day overlap window (window_days = 7, catalogue_available = true).",
                    "Set source to docs/industry_updates_2025_2026/updates_catalog.json when the bundled catalogue is loaded; return INSUFFICIENT_INPUT only if the catalogue or date is unavailable.",
                    "Set has_ranking_update_overlap and suppress_reactive_rewrites to true only when a ranking rollout entry overlaps; count ranking and all overlaps separately.",
                ],
                "output_rule": "Return one JSON object matching output_schema and nothing else.",
            },
            "dynamic_prompt": "Analysis date source (brief generation time, +/-7d against bundled updates_catalog.json): {{research_brief.generated_at}}",
        },
        "L4-910": {
            "purpose": (
                "Build a linked active-2026 JSON-LD @graph for the page grounded in the page archetype, site URL, "
                "site description, first-party evidence, title, slug, opening part and keyword."
            ),
            "reads": [
                {"ref": "L1-001.value", "required": True, "why": "the keyword the page targets, for the about property"},
                {"ref": "L1-002.value", "required": False, "why": "the market the page addresses, for contentLocation and areaServed"},
                {"ref": "L1-000.first_party_evidence", "required": False, "why": "verified credentials, author bio facts, attestations and benchmarks grounding Organization, Person, Service or Product nodes"},
                {"ref": "L1-007.value", "required": False, "why": "verified target site base URL anchoring @id and url values"},
                {"ref": "L1-901.value", "required": False, "why": "page archetype selecting commercial vs editorial primary @graph entities"},
                {"ref": "L1-903.value", "required": False, "why": "overall site and publisher brand description grounding Organization or LocalBusiness identity"},
                {"ref": "L1-905.inferred_subject_vertical", "required": False, "why": "the vertical that sets the articleSection or serviceType"},
                {"ref": "L4-301.value", "required": True, "why": "the meta title, used as the page name and headline"},
                {"ref": "L4-303.value", "required": True, "why": "the canonical slug, used as the page identifier and canonical URL path"},
                {"ref": "L4-901.value", "required": True, "why": "the opening part, used for grounded descriptions"},
                {"ref": "research_brief.own.ranking_url", "required": False, "why": "optional existing ranked URL from the research brief when site URL is unset"},
            ],
            "on_missing_input": (
                "If a required read is absent or empty, return status INSUFFICIENT_INPUT, list each missing ref in missing, "
                "return an empty summary, an empty @graph and an empty items array, return empty strings in author_node, "
                "null for author_bio and confidence, and false for author_evidence_available."
            ),
            "system_instruction": {
                "role": "You assemble a linked active-2026 schema.org @graph for one page strictly from its declared read fields.",
                "rules": [
                    "Emit only nodes from the 11-type active 2026 allowlist (Organization, Person, Product, Offer, Service, LocalBusiness, BreadcrumbList, Event, VideoObject, WebPage, Article) with stable fragment @id links; never emit retired FAQPage or HowTo nodes.",
                    "Anchor @id and url values to L1-007.value (or research_brief.own.ranking_url when L1-007.value is empty) and L4-303.value; never fabricate third-party publisher domains or unverified /terms URLs.",
                    "Emit Organization, Service, Product, Offer, LocalBusiness, Person or BreadcrumbList nodes whenever grounded in L1-903.value, L1-901.value and L1-000.first_party_evidence; omit Offer priceCurrency/availability when no price is supplied.",
                    "Populate author_node, author_bio and author_evidence_available = true when L1-000.first_party_evidence or L1-903.value supplies named author or practitioner credentials; otherwise keep author_node empty strings, author_bio null and author_evidence_available false.",
                    "Return an empty @graph and list missing refs when a required read is absent or empty.",
                ],
                "output_rule": "Return one JSON object matching output_schema and nothing else.",
            },
            "dynamic_prompt": (
                "Build the linked graph for this page.\n"
                "Keyword: {{L1-001.value}}\n"
                "Market: {{L1-002.value}}\n"
                "Page archetype: {{L1-901.value}}\n"
                "Site base URL: {{L1-007.value}}\n"
                "Ranked URL fallback: {{research_brief.own.ranking_url}}\n"
                "Site & brand description: {{L1-903.value}}\n"
                "First-party evidence: {{L1-000.first_party_evidence}}\n"
                "Vertical: {{L1-905.inferred_subject_vertical}}\n"
                "Title: {{L4-301.value}}\n"
                "Slug: {{L4-303.value}}\n"
                "Opening part: {{L4-901.value}}"
            ),
            "graph_item_properties": l4_910_graph_item_props,
        },
        "L4-911": {
            "rules_override": [
                "Write offer_attribute items only from the core_offer, value_anchors, pricing_framing, timeline_promise and risk_reversal_guarantee read fields, and name the source field in source_ref.",
                "Write conversational_qa items with a buyer question in label and a one-sentence answer in value, built only from the read fields.",
                "Write cta_action items from cta_ladder, with the role in label and the call to action in value.",
                "Set min_product_image_px >= 500 (target 1024+ px) and set explicit integer width and height >= 500 (e.g. 1200x1200 or 1024x1024) for commercial product/offer feeds, or null when non-applicable.",
                "Set handling_cutoff_time and minimum_order_value to null unless stated in a read field, and keep compatible_accessories, substitutes and loyalty_labels grounded strictly in read fields.",
                "Do not write a price, cutoff time or minimum order unless a read field states it.",
            ],
        },
        "L5-902": {
            "add_item_dims": True,
            "rules_override": [
                "Write three items in order: a 16:9 item with placement page_header_banner (e.g. 1920x1080 or 1536x864), a 1:1 item with placement square_social_preview (1024x1024+), and a 4:5 item with placement card_preview (1024x1280+), each with explicit integer width >= 500 and height >= 500 (target >= 1024 px).",
                "Reuse the palette, lighting and lens tokens of the locked art direction in every prompt.",
                "Take the subject and action only from the opening promise and add no claim, product or setting it does not state.",
                "Describe camera, lens, composition and lighting in plain visual terms with no camera brand, model or vendor name.",
                "Show no text, numbers, logos or lettering in the image, and write alt_text as a plain description of what is visible.",
                "Begin each negative_prompt with Avoid, and include no text and no identifiable real people.",
                "Write asset_id and filename_slug in lowercase letters and hyphens only, unique within the output.",
                "If the opening promise or the art direction is empty, return INSUFFICIENT_INPUT and empty items.",
                "Write summary as one sentence naming the three placements, and set confidence to null unless supported.",
            ],
        },
        "L5-905": {
            "add_item_dims": True,
            "rules_override": [
                "Write four items in order: core_utility, real_world_context, durability_proof and craftsmanship_close_up, with shot_number 1, 2, 3 and 4, and explicit integer width >= 500 and height >= 500 (target >= 1024x1024).",
                "Populate durability_proof only when a value anchor states a durability or reliability benefit; otherwise set shot_role to an empty string.",
                "Show the offer only as the core offer and value anchors describe it; add no unstated feature, price, guarantee or result.",
                "Show no text, price, guarantee or claim inside any frame.",
                "Set linked_benefit to the buyer_benefit of one value anchor copied verbatim, or an empty string when none applies.",
                "Reuse the locked palette and lighting tokens so the four shots read as one cohesive set.",
                "Begin every negative_prompt with Avoid, and include no text, no logos and no identifiable real people.",
                "If the core offer or the art direction is empty, return INSUFFICIENT_INPUT and empty items.",
            ],
        },
        "L5-908": {
            "scene_durations_4_8_12": True,
            "rules_override": [
                "Write one scene for each planned beat in order, numbered from 1 with scene_id S1, S2, ... and source_beat_order matching beat_order.",
                "Copy narration_text verbatim from the beat's narration_text in L5-907.items, and set narration_ref to the beat's source_ref (or L5-907.items when non-empty).",
                "Assign each scene an explicit render-valid duration_seconds from [4, 8, 12] seconds (or null only on INSUFFICIENT_INPUT) and compute monotonic cumulative start_seconds and end_seconds across scenes.",
                "Write visual, on_screen_text and sfx_cue using only facts and wording grounded in the read fields.",
                "Copy cutdown_aspect_ratios from the beat and place the closing call to action in the final scene on_screen_text when read.",
                "Choose transition from its enum (empty string on scene 1) and write summary as one sentence describing the storyboard.",
            ],
        },
        "L5-909": {
            "add_seed_and_prompt": True,
            "rules_override": [
                "Write one items entry for each storyboard scene in order, copying scene_id, order and duration_seconds ([4, 8, 12]s) exactly.",
                "Include an integer continuity_seed (>= 0) shared across related scenes and a full render-ready prompt string alongside start_frame_prompt, subject_action and camera_move.",
                "Write lighting_continuity and continuity_lock from the locked art direction tokens, keeping continuity_lock consistent across all scenes.",
                "Write alt_text as one plain sentence describing the visible start frame and negative_prompt beginning with Avoid (no on-screen text or distortion).",
                "Use plain descriptive visual language with no model or vendor names.",
            ],
        },
        "L5-910": {
            "rules_override": [
                "Wrap the spoken narration in a single valid <speak>...</speak> SSML root listing scenes in storyboard order, with <mark name=\"S1\"/> at each scene boundary.",
                "Keep spoken words grounded strictly in each scene's narration_text, escaping &, < and > inside spoken text.",
                "Insert explicit timed pauses such as <break time=\"350ms\"/> (200ms..1200ms) or strength attributes between scenes/clauses, and allow inline prosody cues such as (pause), (short pause), or (emphatic) where natural.",
                "Match the brand_voice_and_persona tone and respect all compliance_guardrails with zero banned AI-slop clichés.",
                "Return the complete SSML script string in value.",
            ],
        },
        "L5-911": {
            "add_fish_params": True,
            "rules_override": [
                "Include one primary and one alternate voice_slot entry differing in age_range or register, never naming a real person or vendor.",
                "Populate bounded fish_audio_parameters on each entry (reference_id string, prosody_speed 0.85..1.15, prosody_volume -6.0..6.0, temperature 0.5..0.9, top_p 0.6..0.9, chunk_length 150..300, normalize boolean).",
                "Select pace (slow, moderate, brisk) from script sentence cadence and map emotional_arc across opening, proof and close.",
                "Keep tone aligned with brand_voice_and_persona without assuming unstated accents or demographics.",
            ],
        },
        "L5-912": {
            "add_loudness_fields": True,
            "rules_override": [
                "Emit music and sfx cues in storyboard scene order, copying scene_id, start_sec and end_sec from L5-908 scene timings and wrapping sound_caption in square brackets.",
                "Set mastering targets explicitly: integrated_loudness_lufs = -14.0 (range -16.0..-12.0), true_peak_dbtp = -1.5, and sidechain_ducking_db = -15.0 (range -24.0..-6.0).",
                "Set voiceover_ducking (light, moderate, strong) from primary voice pace and describe music_bed genre, mood, tempo, instrument_palette and music_prompt with zero vendor or model names.",
            ],
        },
        "L5-913": {
            "reads": [
                {"ref": "L5-910.value", "required": True, "why": "the narration script whose spoken words and scene marks form the caption lines"},
                {"ref": "L5-908.items", "required": False, "why": "storyboard scene start_seconds, end_seconds and duration_seconds anchoring monotonic SRT cue timestamps"},
                {"ref": "L1-905.compliance_guardrails", "required": False, "why": "the boundaries the video description and chapter titles must respect"},
            ],
            "dynamic_prompt": (
                "Create caption cues, chapter markers and video metadata from this narration script:\n"
                "{{L5-910.value}}\n\n"
                "Storyboard scene timings:\n"
                "{{L5-908.items}}\n\n"
                "Compliance guardrails:\n"
                "{{L1-905.compliance_guardrails}}"
            ),
            "rules_override": [
                "Split spoken words from L5-910.value (stripping SSML/prosody tags) into sequential caption items indexed from 1 with matching scene_id from <mark/> tags.",
                "When L5-908.items supplies non-null scene start_seconds/end_seconds or duration_seconds, set timings_available = true, assign monotonic numeric start and end seconds on every cue and chapter, and format numbered HH:MM:SS,mmm --> HH:MM:SS,mmm cues in srt; otherwise set timings_available = false, timings to null, and srt to empty string.",
                "Keep chapter titles and VideoObject (@context https://schema.org, @type VideoObject) name/description strictly within narration facts and compliance_guardrails.",
            ],
        },
        "L6-901": {
            "ssr_builder_enabled": True,
            "rules_override": [
                "Compile semantic SSR HTML deterministically via python_stdlib_ssr_builder from L4-901..L4-906, L4-907 and L4-910, setting rendered_html_available = true and execution_tool = python_stdlib_ssr_builder.",
                "Compute exact prose_unique_tokens, html_unique_tokens, ssr_html_bytes and ssr_token_coverage (>= 0.90 required to pass VAL_SSR_PARITY_90).",
                "Verify headings (L6-901-HEADING), JSON-LD @graph presence and body alignment (L6-901-SCHEMA_TEXT), and raw-HTML token parity >= 0.90 (L6-901-RENDER).",
            ],
        },
        "L6-502": {
            "reads": [
                {"ref": "L1-901.value", "required": True, "why": "page archetype copied into content_type and selecting website vs article open_graph.og_type"},
                {"ref": "L1-007.value", "required": False, "why": "verified site base URL joined with L4-303.value to form canonical_url and open_graph.og_url"},
                {"ref": "L4-301.value", "required": True, "why": "SEO meta title, copied to meta_title and open_graph.og_title"},
                {"ref": "L4-302.value", "required": True, "why": "SEO meta description, copied to meta_description and open_graph.og_description"},
                {"ref": "L4-303.value", "required": True, "why": "canonical URL slug, inventoried as the page address part"},
                {"ref": "L4-901.value", "required": True, "why": "part 01 body, checked for presence and inventoried"},
                {"ref": "L4-906.value", "required": True, "why": "part 06 body, checked for presence and inventoried"},
                {"ref": "L4-907.items", "required": True, "why": "grounded FAQ pairs, checked for presence and inventoried"},
                {"ref": "L4-910.json_ld", "required": True, "why": "2026 JSON-LD graph, checked for presence and inventoried"},
                {"ref": "L5-902.items", "required": False, "why": "optional hero image asset (DEFERRED_TO_PHASE_2 during Phase 1 defer_media=true)"},
                {"ref": "L5-909.items", "required": False, "why": "video scene prompts, inventoried when a video is produced"},
                {"ref": "L5-910.value", "required": False, "why": "voiceover script, inventoried when a voiceover is produced"},
                {"ref": "L6-501.status", "required": True, "why": "quality report status, a non-OK status blocks the row"},
                {"ref": "L6-501.items", "required": False, "why": "quality check items, an error/FAIL item blocks the row"},
                {"ref": "L6-901.status", "required": True, "why": "SSR audit status, a non-OK status blocks the row"},
                {"ref": "L6-901.items", "required": False, "why": "SSR audit items, a fail result blocks the row"},
                {"ref": "L6-901.ssr_token_coverage", "required": False, "why": "SSR token parity ratio, copied to ssr_token_coverage"},
            ],
            "on_missing_input": (
                "If any required read is absent or empty, return status INSUFFICIENT_INPUT, list each missing required ref "
                "in missing, set publish_status to BLOCKED with one blocking_reasons entry per missing required ref, and keep "
                "human_review.required true with empty approval fields. When L5-902.items is absent during Phase 1 defer_media=true, "
                "mark hero_image readiness DEFERRED_TO_PHASE_2 / DEFERRED_TO_LATER_STAGE without blocking AWAITING_HUMAN_REVIEW."
            ),
            "dynamic_prompt": (
                "Assemble the publish manifest from these read fields.\n"
                "Page archetype: {{L1-901.value}}\n"
                "Site base URL: {{L1-007.value}}\n"
                "Meta title: {{L4-301.value}}\n"
                "Meta description: {{L4-302.value}}\n"
                "Canonical slug: {{L4-303.value}}\n"
                "Part 01: {{L4-901.value}}\n"
                "Part 06: {{L4-906.value}}\n"
                "FAQ pairs: {{L4-907.items}}\n"
                "Schema graph: {{L4-910.json_ld}}\n"
                "Hero image assets: {{L5-902.items}}\n"
                "Video scene prompts: {{L5-909.items}}\n"
                "Voiceover script: {{L5-910.value}}\n"
                "Quality report status: {{L6-501.status}}\n"
                "Quality report items: {{L6-501.items}}\n"
                "SSR status: {{L6-901.status}}\n"
                "SSR items: {{L6-901.items}}\n"
                "SSR token coverage: {{L6-901.ssr_token_coverage}}"
            ),
            "rules_override": [
                "Populate content_type from L1-901.value and build canonical_url by joining L1-007.value and L4-303.value (without inventing domains when L1-007.value is empty).",
                "Copy meta_title from L4-301.value and meta_description from L4-302.value, and populate open_graph (website for sales/service, article for blog/deep-dive; og_image_ref from L5-902 hero asset when present, empty string when deferred).",
                "Mark L5 media artifacts DEFERRED_TO_PHASE_2 or DEFERRED_TO_LATER_STAGE when Phase 1 defer_media=true omits L5-902.items; never block Phase 1 text review on deferred media.",
                "Add a blocking_reasons entry for any L6-501 error/FAIL item, L6-901 fail item, or research/evidence gate failure, setting publish_status to BLOCKED when blocking_reasons is non-empty and AWAITING_HUMAN_REVIEW otherwise (APPROVED_FOR_PUBLISH is set only after verified human sign-off).",
                "Keep human_review.required = true and leave approved_by, approved_at and notes empty during automated runs.",
            ],
        },
        "L6-515": {
            "on_missing_input": (
                "All L5 media reads are optional during Phase 1 defer_media=true: when L5 inputs are deferred or empty, "
                "return status OK with items = [], total_assets = 0, and summary noting media is deferred to Phase 2."
            ),
            "rules_override": [
                "Queue one items entry per present L5 asset across L5-902, L5-903, L5-904, L5-906, L5-909, L5-910, L5-912, L5-913 and L5-914 in deterministic order.",
                "When Phase 1 runs with defer_media=true and L5-902.items is absent, return status OK, items = [], total_assets = 0, and media_status = DEFERRED_TO_LATER_STAGE (or DEFERRED_TO_PHASE_2) without failing.",
                "Wire L5-914 cutdown depends_on_asset_ids to L5-909 scene asset IDs and use pointer refs (never raw text copies) in prompt_or_script_ref.",
                "Set item status to QUEUED when ready, DEFERRED_TO_PHASE_2 / DEFERRED_TO_LATER_STAGE when deferred, or BLOCKED when an upstream dependency is missing; never name a model or vendor.",
            ],
        },
    }


def _mutate_output_schema_for_field(fid: str, schema: dict[str, Any], patch_cfg: dict[str, Any]) -> bool:
    """Apply v4.8.17 JSON Schema refinements in-place to an output_schema / json_schema dict."""
    changed = False
    props = schema.setdefault("properties", {})

    if fid == "L4-910":
        graph_items = (
            props.get("json_ld", {})
            .get("properties", {})
            .get("@graph", {})
            .get("items", {})
        )
        if isinstance(graph_items, dict):
            target_props = patch_cfg["graph_item_properties"]
            if graph_items.get("properties") != target_props:
                graph_items["properties"] = copy.deepcopy(target_props)
                changed = True
        node_type_prop = (
            props.get("items", {})
            .get("items", {})
            .get("properties", {})
            .get("node_type")
        )
        if isinstance(node_type_prop, dict) and node_type_prop.get("enum") != ACTIVE_2026_SCHEMA_TYPES:
            node_type_prop["enum"] = list(ACTIVE_2026_SCHEMA_TYPES)
            changed = True

    elif fid in ("L5-902", "L5-905") and patch_cfg.get("add_item_dims"):
        item_obj = props.get("items", {}).get("items", {})
        if isinstance(item_obj, dict):
            iprops = item_obj.setdefault("properties", {})
            w_spec = {"type": "integer", "minimum": 500}
            h_spec = {"type": "integer", "minimum": 500}
            if iprops.get("width") != w_spec or iprops.get("height") != h_spec:
                iprops["width"] = w_spec
                iprops["height"] = h_spec
                changed = True

    elif fid == "L5-908" and patch_cfg.get("scene_durations_4_8_12"):
        item_props = props.get("items", {}).get("items", {}).get("properties", {})
        dur_spec = {"type": ["number", "null"], "enum": [4, 8, 12, None]}
        if isinstance(item_props, dict) and item_props.get("duration_seconds") != dur_spec:
            item_props["duration_seconds"] = dur_spec
            changed = True

    elif fid == "L5-909" and patch_cfg.get("add_seed_and_prompt"):
        item_obj = props.get("items", {}).get("items", {})
        if isinstance(item_obj, dict):
            iprops = item_obj.setdefault("properties", {})
            dur_spec = {"type": ["number", "null"], "enum": [4, 8, 12, None]}
            seed_spec = {"type": "integer", "minimum": 0}
            prompt_spec = {"type": "string"}
            if (
                iprops.get("duration_seconds") != dur_spec
                or iprops.get("continuity_seed") != seed_spec
                or iprops.get("prompt") != prompt_spec
            ):
                iprops["duration_seconds"] = dur_spec
                iprops["continuity_seed"] = seed_spec
                iprops["prompt"] = prompt_spec
                changed = True

    elif fid == "L5-911" and patch_cfg.get("add_fish_params"):
        item_obj = props.get("items", {}).get("items", {})
        if isinstance(item_obj, dict):
            iprops = item_obj.setdefault("properties", {})
            fish_spec = {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "reference_id",
                    "prosody_speed",
                    "prosody_volume",
                    "temperature",
                    "top_p",
                    "chunk_length",
                    "normalize",
                ],
                "properties": {
                    "reference_id": {"type": "string"},
                    "prosody_speed": {"type": "number", "minimum": 0.85, "maximum": 1.15},
                    "prosody_volume": {"type": "number", "minimum": -6.0, "maximum": 6.0},
                    "temperature": {"type": "number", "minimum": 0.5, "maximum": 0.9},
                    "top_p": {"type": "number", "minimum": 0.6, "maximum": 0.9},
                    "chunk_length": {"type": "integer", "minimum": 150, "maximum": 300},
                    "normalize": {"type": "boolean"},
                },
            }
            if iprops.get("fish_audio_parameters") != fish_spec:
                iprops["fish_audio_parameters"] = fish_spec
                changed = True

    elif fid == "L5-912" and patch_cfg.get("add_loudness_fields"):
        lufs_spec = {"type": ["number", "null"], "minimum": -16.0, "maximum": -12.0}
        dbtp_spec = {"type": ["number", "null"], "enum": [-1.5, None]}
        duck_spec = {"type": ["number", "null"], "minimum": -24.0, "maximum": -6.0}
        if (
            props.get("integrated_loudness_lufs") != lufs_spec
            or props.get("true_peak_dbtp") != dbtp_spec
            or props.get("sidechain_ducking_db") != duck_spec
        ):
            props["integrated_loudness_lufs"] = lufs_spec
            props["true_peak_dbtp"] = dbtp_spec
            props["sidechain_ducking_db"] = duck_spec
            changed = True

    elif fid == "L6-901" and patch_cfg.get("ssr_builder_enabled"):
        rha_spec = {"type": "boolean"}
        et_spec = {
            "type": "string",
            "enum": ["", "python_stdlib_ssr_builder", "python_stdlib_tool", "text_only_check"],
        }
        if props.get("rendered_html_available") != rha_spec or props.get("execution_tool") != et_spec:
            props["rendered_html_available"] = rha_spec
            props["execution_tool"] = et_spec
            changed = True

    elif fid == "L6-502":
        pub_spec = {
            "type": "string",
            "enum": ["AWAITING_HUMAN_REVIEW", "APPROVED_FOR_PUBLISH", "BLOCKED", ""],
        }
        readiness_spec = {
            "type": "string",
            "enum": ["READY", "MISSING", "BLOCKED", "DEFERRED_TO_PHASE_2", "DEFERRED_TO_LATER_STAGE", ""],
        }
        media_spec = {
            "type": "string",
            "enum": ["READY", "PENDING", "DEFERRED_TO_PHASE_2", "DEFERRED_TO_LATER_STAGE", ""],
        }
        if props.get("publish_status") != pub_spec:
            props["publish_status"] = pub_spec
            changed = True
        if props.get("media_status") != media_spec:
            props["media_status"] = media_spec
            changed = True
        item_props = props.get("items", {}).get("items", {}).get("properties", {})
        if isinstance(item_props, dict) and item_props.get("readiness") != readiness_spec:
            item_props["readiness"] = readiness_spec
            changed = True

    elif fid == "L6-515":
        status_spec = {
            "type": "string",
            "enum": ["QUEUED", "BLOCKED", "DEFERRED_TO_PHASE_2", "DEFERRED_TO_LATER_STAGE", ""],
        }
        media_spec = {
            "type": "string",
            "enum": ["READY", "PENDING", "DEFERRED_TO_PHASE_2", "DEFERRED_TO_LATER_STAGE", "EMPTY", ""],
        }
        if props.get("media_status") != media_spec:
            props["media_status"] = media_spec
            changed = True
        item_props = props.get("items", {}).get("items", {}).get("properties", {})
        if isinstance(item_props, dict) and item_props.get("status") != status_spec:
            item_props["status"] = status_spec
            changed = True

    return changed


def sync_stage_contracts_v4_8_17(contracts_dir: Path | str | None = None) -> list[str]:
    """Sync `waterfall-contracts/contracts/L1,L4,L5,L6.json` with v4.8.17 contracts."""
    cdir = Path(contracts_dir) if contracts_dir else DEFAULT_CONTRACTS_DIR
    patches = _column_contract_patches()
    modified_files: list[str] = []

    for stage_name in ("L1", "L4", "L5", "L6"):
        fpath = cdir / f"{stage_name}.json"
        if not fpath.is_file():
            continue
        doc = json.loads(fpath.read_text(encoding="utf-8"))
        stage_changed = False
        for col in doc.get("columns", []):
            fid = col.get("field_id")
            if fid not in patches:
                continue
            pcfg = patches[fid]
            if "purpose" in pcfg and col.get("purpose") != pcfg["purpose"]:
                col["purpose"] = pcfg["purpose"]
                stage_changed = True
            if "reads" in pcfg and col.get("reads") != pcfg["reads"]:
                col["reads"] = copy.deepcopy(pcfg["reads"])
                stage_changed = True
            if fid == "L6-515":
                new_reads = []
                for r in col.get("reads", []):
                    rc = dict(r)
                    if rc.get("ref") == "L5-902.items":
                        rc["required"] = False
                    new_reads.append(rc)
                if col.get("reads") != new_reads:
                    col["reads"] = new_reads
                    stage_changed = True
            if "on_missing_input" in pcfg and col.get("on_missing_input") != pcfg["on_missing_input"]:
                col["on_missing_input"] = pcfg["on_missing_input"]
                stage_changed = True
            if "system_instruction" in pcfg and col.get("system_instruction") != pcfg["system_instruction"]:
                col["system_instruction"] = copy.deepcopy(pcfg["system_instruction"])
                stage_changed = True
            if "rules_override" in pcfg:
                si = col.setdefault("system_instruction", {})
                if si.get("rules") != pcfg["rules_override"]:
                    si["rules"] = list(pcfg["rules_override"])
                    stage_changed = True
            if "dynamic_prompt" in pcfg and col.get("dynamic_prompt") != pcfg["dynamic_prompt"]:
                col["dynamic_prompt"] = pcfg["dynamic_prompt"]
                stage_changed = True
            if isinstance(col.get("output_schema"), dict):
                if _mutate_output_schema_for_field(fid, col["output_schema"], pcfg):
                    stage_changed = True

        if stage_changed:
            fpath.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            modified_files.append(str(fpath))
    return modified_files


def _to_row_prompt(contract_prompt: str) -> str:
    return _CONTRACT_TOKEN_RE.sub(r"{{row.\1.\2}}", contract_prompt)


def apply_v4_8_17_patches(spec: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Apply all 33 v4.8.17 specification & contract fixes idempotently. Returns (patched_spec, changes)."""
    data = copy.deepcopy(spec)
    changes: list[str] = []

    # 1. Revision & parameterized ${GCP_PROJECT} governance
    _set_if_diff(data, "spec_revision", "v4.8.17", "root.spec_revision -> v4.8.17", changes)
    rrm = data.get("release_revision_manifest")
    if isinstance(rrm, dict):
        _set_if_diff(rrm, "spec_revision", "v4.8.17", "release_revision_manifest.spec_revision -> v4.8.17", changes)
        _set_if_diff(
            rrm,
            "target_gcp_project",
            "${GCP_PROJECT}",
            "release_revision_manifest.target_gcp_project -> ${GCP_PROJECT}",
            changes,
        )
        _set_if_diff(
            rrm,
            "released_at_utc",
            "2026-12-29T18:03:00Z",
            "release_revision_manifest.released_at_utc -> 2026-12-29T18:03:00Z",
            changes,
        )
        _set_if_diff(
            rrm,
            "primary_region",
            "europe-west2",
            "release_revision_manifest.primary_region -> europe-west2",
            changes,
        )
        deployed = rrm.get("deployed_cloud_run_revisions")
        if isinstance(deployed, dict):
            runner = deployed.get("seo-waterfall-v2-runner")
            if isinstance(runner, dict):
                _set_if_diff(
                    runner,
                    "latest_ready_revision",
                    "seo-waterfall-v2-runner-00024-2n2",
                    "release_revision_manifest.deployed_cloud_run_revisions.seo-waterfall-v2-runner.latest_ready_revision -> seo-waterfall-v2-runner-00024-2n2",
                    changes,
                )
                _set_if_diff(
                    runner,
                    "image_digest",
                    "sha256:770d104a5c25b6fa43bd3646fe4cd1b22d1d62849e013fef61d164f9d662755c",
                    "release_revision_manifest.deployed_cloud_run_revisions.seo-waterfall-v2-runner.image_digest -> sha256:770d104a...",
                    changes,
                )
            ss_api = deployed.get("search-silo-api")
            if isinstance(ss_api, dict):
                _set_if_diff(
                    ss_api,
                    "latest_ready_revision",
                    "search-silo-api-00049-zlg",
                    "release_revision_manifest.deployed_cloud_run_revisions.search-silo-api.latest_ready_revision -> search-silo-api-00049-zlg",
                    changes,
                )
                _set_if_diff(
                    ss_api,
                    "image_digest",
                    "sha256:bf11456fa1ec77e6f8c2c14d9b1a40c609680590f7bf1333f736036d690d0e41",
                    "release_revision_manifest.deployed_cloud_run_revisions.search-silo-api.image_digest -> sha256:bf11456f...",
                    changes,
                )
        bm = rrm.get("verified_production_benchmark")
        if isinstance(bm, dict):
            _set_if_diff(
                bm,
                "completed_columns",
                "46/46",
                "release_revision_manifest.verified_production_benchmark.completed_columns -> 46/46",
                changes,
            )
            _set_if_diff(
                bm,
                "phase_scope",
                "Phase 1 text-only (defer_media=true)",
                "release_revision_manifest.verified_production_benchmark.phase_scope -> Phase 1 text-only (defer_media=true)",
                changes,
            )
            _set_if_diff(
                bm,
                "completed_columns_scope",
                "46/46 = 60 active columns minus the 14 L5 media columns; not a 60/60 media-inclusive run",
                "release_revision_manifest.verified_production_benchmark.completed_columns_scope reconciled to Phase 1 text-only",
                changes,
            )
            _set_if_diff(
                bm,
                "artifact_provenance",
                (
                    "No E2E artifact (L4 outputs, L6-501 report, score/trace) for this benchmark is persisted in the repo; "
                    "data/reports/five_model_council_selfcheck_report.json is dry_run=true and is not live-run evidence."
                ),
                "release_revision_manifest.verified_production_benchmark.artifact_provenance reconciled to dry-run/non-persisted disclosure",
                changes,
            )
            _set_if_diff(
                bm,
                "live_artifact_persisted",
                False,
                "release_revision_manifest.verified_production_benchmark.live_artifact_persisted -> False",
                changes,
            )
        hist = list(rrm.get("revision_history") or [])
        if not any(isinstance(h, dict) and h.get("revision") == "v4.8.17" for h in hist):
            hist.append(
                {
                    "revision": "v4.8.17",
                    "summary": (
                        "Root Draft 2020-12 $defs property bindings, 11-type active 2026 L4-910 @graph + grounded "
                        "author_bio, deterministic L6-901 SSR builder, Phase 1 defer_media optional L5 reads on "
                        "L6-502/L6-515, L1-902 updates_catalog.json (+/-7d), L4-911/L5-902/L5-905 image dimensions, "
                        "Phase 2 L5-908..L5-913 video/TTS/loudness/SRT contracts, vendor-neutral COUNCIL_MODEL_SLOT_1..5, "
                        "and /v2/provider-circuit-status health-15m."
                    ),
                }
            )
            rrm["revision_history"] = hist
            changes.append("release_revision_manifest.revision_history: appended v4.8.17")

    # 2. Root spec_json_schema $defs bindings + ValidationRuleSpec is_active / inactive_reason
    sjs = data.setdefault("spec_json_schema", {})
    defs = sjs.setdefault("$defs", {})
    vrs_props = defs.setdefault("ValidationRuleSpec", {}).setdefault("properties", {})
    if vrs_props.get("is_active") != {"type": "boolean"}:
        vrs_props["is_active"] = {"type": "boolean"}
        changes.append("spec_json_schema.$defs.ValidationRuleSpec.properties.is_active added")
    if vrs_props.get("inactive_reason") != {"type": "string"}:
        vrs_props["inactive_reason"] = {"type": "string"}
        changes.append("spec_json_schema.$defs.ValidationRuleSpec.properties.inactive_reason added")

    desired_root_props = {
        "columns": {
            "type": "array",
            "minItems": 60,
            "maxItems": 60,
            "items": {"$ref": "#/$defs/ActiveColumnSpec"},
        },
        "retired_columns": {
            "type": "array",
            "minItems": 176,
            "maxItems": 176,
            "items": {"$ref": "#/$defs/RetiredColumnSpec"},
        },
        "content_type_templates": {
            "type": "array",
            "minItems": 4,
            "maxItems": 4,
            "items": {"$ref": "#/$defs/ArchetypeTemplateSpec"},
        },
        "validation_rules_registry": {
            "type": "array",
            "minItems": 28,
            "items": {"$ref": "#/$defs/ValidationRuleSpec"},
        },
    }
    root_props = sjs.setdefault("properties", {})
    for pk, pv in desired_root_props.items():
        if root_props.get(pk) != pv:
            root_props[pk] = copy.deepcopy(pv)
            changes.append(f"spec_json_schema.properties.{pk} wired to $defs")

    # 3. Column contract patches (L1-902, L4-910, L4-911, L5-902, L5-905, L5-908..L5-913, L6-901, L6-502, L6-515)
    col_patches = _column_contract_patches()
    cols = data.get("columns") or []
    active_by_id = {c["field_id"]: c for c in cols if isinstance(c, dict) and c.get("field_id")}

    for col in cols:
        fid = col.get("field_id")
        if fid not in col_patches:
            continue
        pcfg = col_patches[fid]
        ic = col.setdefault("input_contract", {"reads": [], "contract_version": "1.0"})
        oc = col.setdefault("output_contract", {})
        si = col.setdefault("system_instruction", {})

        if "reads" in pcfg and ic.get("reads") != pcfg["reads"]:
            ic["reads"] = copy.deepcopy(pcfg["reads"])
            changes.append(f"{fid}.input_contract.reads updated")
        if fid == "L6-515":
            upd_reads = []
            for r in ic.get("reads", []):
                rc = dict(r)
                if rc.get("ref") == "L5-902.items":
                    rc["required"] = False
                upd_reads.append(rc)
            if ic.get("reads") != upd_reads:
                ic["reads"] = upd_reads
                changes.append("L6-515.input_contract.reads[L5-902.items].required -> False")

        if "purpose" in pcfg and si.get("objective") != pcfg["purpose"]:
            si["objective"] = pcfg["purpose"]
            changes.append(f"{fid}.system_instruction.objective updated")

        if "system_instruction" in pcfg:
            src_si = pcfg["system_instruction"]
            for sk in ("role", "rules", "output_rule"):
                if si.get(sk) != src_si[sk]:
                    si[sk] = copy.deepcopy(src_si[sk])
                    changes.append(f"{fid}.system_instruction.{sk} updated")

        if "rules_override" in pcfg and si.get("rules") != pcfg["rules_override"]:
            si["rules"] = list(pcfg["rules_override"])
            changes.append(f"{fid}.system_instruction.rules updated")

        if "on_missing_input" in pcfg:
            omi = pcfg["on_missing_input"]
            for target_d, target_k, lbl in (
                (col, "insufficient_input_behavior", f"{fid}.insufficient_input_behavior"),
                (si, "on_missing_input", f"{fid}.system_instruction.on_missing_input"),
                (oc, "on_missing_input", f"{fid}.output_contract.on_missing_input"),
            ):
                if target_d.get(target_k) != omi:
                    target_d[target_k] = omi
                    changes.append(f"{lbl} updated")

        if isinstance(col.get("insufficient_input"), dict):
            req_reads = [r["ref"] for r in ic.get("reads", []) if r.get("required")]
            desired_ii = {
                "status": "INSUFFICIENT_INPUT",
                "on_missing_input": col.get("insufficient_input_behavior", ""),
                "required_reads": req_reads,
            }
            if col["insufficient_input"] != desired_ii:
                col["insufficient_input"] = desired_ii
                changes.append(f"{fid}.insufficient_input synchronized")

        if "dynamic_prompt" in pcfg:
            row_dp = _to_row_prompt(pcfg["dynamic_prompt"])
            if col.get("dynamic_prompt") != row_dp:
                col["dynamic_prompt"] = row_dp
                changes.append(f"{fid}.dynamic_prompt updated")

        js = oc.get("json_schema")
        if isinstance(js, dict):
            if _mutate_output_schema_for_field(fid, js, pcfg):
                oc["value_json_schema"] = copy.deepcopy(js)
                new_tpl = enforcer.build_insufficient_input_template(js)
                oc["insufficient_input_template"] = copy.deepcopy(new_tpl)
                col["insufficient_input_template"] = copy.deepcopy(new_tpl)
                changes.append(f"{fid}.output_contract.json_schema + insufficient_input_template updated")
            elif oc.get("value_json_schema") != js:
                oc["value_json_schema"] = copy.deepcopy(js)
                changes.append(f"{fid}.output_contract.value_json_schema synced")

    # 4. Render engine providers (alibaba / happyhorse on all 8 image/video engines)
    routing = data.setdefault("external_runtime_routing_config", {})
    for eng_id, eng in (routing.get("render_engines") or {}).items():
        if not isinstance(eng, dict):
            continue
        if eng_id in ALIBABA_RENDER_ENGINES and eng.get("provider") != "alibaba":
            eng["provider"] = "alibaba"
            changes.append(f"render_engines[{eng_id}].provider -> 'alibaba'")
        elif eng_id in HAPPYHORSE_RENDER_ENGINES and eng.get("provider") != "happyhorse":
            eng["provider"] = "happyhorse"
            changes.append(f"render_engines[{eng_id}].provider -> 'happyhorse'")

    # 5. Excel workbook 63-col envelope unwrap documentation
    excel_schema = data.setdefault("excel_workbook_63col_schema", {})
    _set_if_diff(
        excel_schema,
        "cell_unwraps_envelope_value",
        True,
        "excel_workbook_63col_schema.cell_unwraps_envelope_value -> True",
        changes,
    )
    _set_if_diff(
        excel_schema,
        "envelope_unwrap_rule",
        "When a column emits a contract envelope {status, missing, value}, workbook export writes the unwrapped value directly into the cell.",
        "excel_workbook_63col_schema.envelope_unwrap_rule added",
        changes,
    )

    # 6. Runtime governance: ${GCP_PROJECT}, COUNCIL_MODEL_SLOT_1..5, and health-15m -> /v2/provider-circuit-status
    rt_cfg = data.setdefault("runtime_and_self_improvement_configurations", {})
    cr_cfg = rt_cfg.setdefault("cloud_run_deployment_config", {})
    _set_if_diff(
        cr_cfg,
        "target_gcp_project",
        "${GCP_PROJECT}",
        "cloud_run_deployment_config.target_gcp_project -> ${GCP_PROJECT}",
        changes,
    )

    council_cfg = rt_cfg.setdefault("five_vendor_escalation_council_config", {})
    _set_if_diff(
        council_cfg,
        "vendor_slot_env_bindings",
        list(VENDOR_NEUTRAL_COUNCIL_ENV_SLOTS),
        "five_vendor_escalation_council_config.vendor_slot_env_bindings -> COUNCIL_MODEL_SLOT_1..5",
        changes,
    )
    _set_if_diff(
        council_cfg,
        "claude_excluded_by_default",
        True,
        "five_vendor_escalation_council_config.claude_excluded_by_default -> True",
        changes,
    )

    for job in rt_cfg.get("cloud_scheduler_15m_jobs") or []:
        if isinstance(job, dict) and job.get("job_name") == "seo-waterfall-v2-health-15m":
            if job.get("route") != "/v2/provider-circuit-status":
                job["route"] = "/v2/provider-circuit-status"
                job["method"] = "GET"
                changes.append("runtime cloud_scheduler_15m_jobs[health-15m].route -> /v2/provider-circuit-status")

    api_schemas = data.setdefault("cloudrun_http_api_schemas", {})
    _set_if_diff(
        api_schemas,
        "target_gcp_project",
        "${GCP_PROJECT}",
        "cloudrun_http_api_schemas.target_gcp_project -> ${GCP_PROJECT}",
        changes,
    )
    health_sched_binding = {
        "job_name": "seo-waterfall-v2-health-15m",
        "schedule": "*/15 * * * *",
        "region": "europe-west2",
        "oidc_authenticated": True,
        "method": "GET",
        "route": "/v2/provider-circuit-status",
    }
    for ep in api_schemas.get("endpoints") or []:
        if not isinstance(ep, dict):
            continue
        if ep.get("route") == "/health" and "cloud_scheduler_binding" in ep:
            ep.pop("cloud_scheduler_binding", None)
            changes.append("GET /health: removed health-15m scheduler binding")
        elif ep.get("route") == "/v2/provider-circuit-status":
            if ep.get("cloud_scheduler_binding") != health_sched_binding:
                ep["cloud_scheduler_binding"] = copy.deepcopy(health_sched_binding)
                changes.append("GET /v2/provider-circuit-status: attached health-15m scheduler binding")
    rebuilt_sched_jobs = [
        copy.deepcopy(ep["cloud_scheduler_binding"])
        for ep in (api_schemas.get("endpoints") or [])
        if isinstance(ep, dict) and "cloud_scheduler_binding" in ep
    ]
    if api_schemas.get("cloud_scheduler_jobs") != rebuilt_sched_jobs:
        api_schemas["cloud_scheduler_jobs"] = rebuilt_sched_jobs
        changes.append("cloudrun_http_api_schemas.cloud_scheduler_jobs synchronized")

    # 7. Recompute depends_on, upstream_left_to_right_tokens, and audit counters (267 tokens, 299 reads)
    total_reads = 0
    for col in cols:
        fid = col["field_id"]
        dp_str = str(col.get("dynamic_prompt") or "")
        new_tokens = sorted(set(_ROW_FULL_TOKEN_RE.findall(dp_str)))
        if col.get("upstream_left_to_right_tokens") != new_tokens:
            col["upstream_left_to_right_tokens"] = new_tokens
            changes.append(f"{fid}.upstream_left_to_right_tokens recomputed ({len(new_tokens)})")

        body_wo_tokens = json.dumps({k: v for k, v in col.items() if k != "upstream_left_to_right_tokens"})
        deps = list(col.get("depends_on") or [])
        for ref_col in sorted(set(_ROW_COL_TOKEN_RE.findall(body_wo_tokens))):
            if ref_col != fid and ref_col in active_by_id and ref_col not in deps:
                deps.append(ref_col)
        for r in (col.get("input_contract") or {}).get("reads") or []:
            root = str(r.get("ref") or "").split(".")[0]
            if root != fid and root in active_by_id and root not in deps:
                deps.append(root)
        if col.get("depends_on") != deps:
            col["depends_on"] = deps
            changes.append(f"{fid}.depends_on recomputed -> {deps}")
        total_reads += len((col.get("input_contract") or {}).get("reads") or [])

    total_tokens = sum(len(c.get("upstream_left_to_right_tokens") or []) for c in cols)
    if isinstance(data.get("contracts_applied"), dict):
        _set_if_diff(
            data["contracts_applied"],
            "field_level_refs",
            total_reads,
            f"contracts_applied.field_level_refs -> {total_reads}",
            changes,
        )
    audit = data.setdefault("wiring_verification_audit", {})
    _set_if_diff(
        audit,
        "total_nested_left_to_right_row_refs",
        total_tokens,
        f"wiring_verification_audit.total_nested_left_to_right_row_refs -> {total_tokens}",
        changes,
    )
    _set_if_diff(
        audit,
        "total_input_contract_reads",
        total_reads,
        f"wiring_verification_audit.total_input_contract_reads -> {total_reads}",
        changes,
    )

    return data, changes


def _check_kahn_60node_acyclicity(cols: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    by_id = {c["field_id"]: c for c in cols if isinstance(c, dict) and c.get("field_id")}
    if len(by_id) != 60:
        return [f"Expected 60 unique active column IDs for Kahn DAG check, got {len(by_id)}"]

    in_deg: dict[str, int] = {fid: 0 for fid in by_id}
    adj: dict[str, list[str]] = collections.defaultdict(list)
    for fid, col in by_id.items():
        lvl = int(col.get("waterfall_level") or 0)
        for dep in col.get("depends_on") or []:
            if dep == fid:
                errors.append(f"Self-dependency on {fid}")
                continue
            if dep not in by_id:
                errors.append(f"{fid} depends_on unknown/retired column {dep}")
                continue
            dep_lvl = int(by_id[dep].get("waterfall_level") or 0)
            if dep_lvl > lvl:
                errors.append(f"Forward-stage dependency {fid} (L{lvl}) -> {dep} (L{dep_lvl})")
            adj[dep].append(fid)
            in_deg[fid] += 1

    q = collections.deque(sorted(fid for fid, d in in_deg.items() if d == 0))
    visited = 0
    while q:
        u = q.popleft()
        visited += 1
        for v in sorted(adj[u]):
            in_deg[v] -= 1
            if in_deg[v] == 0:
                q.append(v)
    if visited != 60:
        stuck = sorted(fid for fid, d in in_deg.items() if d > 0)
        errors.append(f"Kahn 60-node topological sort detected cycle across {len(stuck)} nodes: {stuck}")
    return errors


def validate_v4_8_17_spec(spec: dict[str, Any]) -> list[str]:
    """Validate Draft 2020-12 root + $defs bindings, 60-node Kahn DAG acyclicity, and all v4.8.17 invariants."""
    errors: list[str] = []

    schema = spec.get("spec_json_schema")
    if not isinstance(schema, dict):
        return ["spec_json_schema missing or not a dict"]
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:
        errors.append(f"Draft202012Validator.check_schema failed: {exc}")

    root_props = schema.get("properties") or {}
    for req_prop in ("columns", "retired_columns", "content_type_templates", "validation_rules_registry"):
        if req_prop not in root_props:
            errors.append(f"spec_json_schema.properties missing $defs array binding for {req_prop!r}")

    vrs_props = ((schema.get("$defs") or {}).get("ValidationRuleSpec") or {}).get("properties") or {}
    for rk in ("is_active", "inactive_reason"):
        if rk not in vrs_props:
            errors.append(f"ValidationRuleSpec.properties missing {rk!r}")

    for err in sorted(Draft202012Validator(schema).iter_errors(spec), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"root Draft 2020-12 validation error at {loc}: {err.message}")

    cols = spec.get("columns") or []
    errors.extend(_check_kahn_60node_acyclicity(cols))
    by_id = {c["field_id"]: c for c in cols if isinstance(c, dict) and c.get("field_id")}

    # Per-column output_contract.json_schema Draft 2020-12 meta-schema validation
    for fid, col in by_id.items():
        oc_js = (col.get("output_contract") or {}).get("json_schema")
        if not isinstance(oc_js, dict):
            errors.append(f"{fid}: missing output_contract.json_schema")
            continue
        try:
            Draft202012Validator.check_schema(oc_js)
        except Exception as exc:
            errors.append(f"{fid}: invalid Draft 2020-12 output_contract.json_schema: {exc}")

    # Targeted v4.8.17 contract checks
    l4_910 = by_id.get("L4-910", {})
    l4_910_types = (
        (((l4_910.get("output_contract") or {}).get("json_schema") or {})
         .get("properties", {})
         .get("json_ld", {})
         .get("properties", {})
         .get("@graph", {})
         .get("items", {})
         .get("properties", {})
         .get("@type", {})
         .get("enum"))
    )
    if l4_910_types != ACTIVE_2026_SCHEMA_TYPES:
        errors.append(f"L4-910 @graph @type enum mismatch: {l4_910_types}")
    l4_910_reads = {r.get("ref") for r in (l4_910.get("input_contract") or {}).get("reads") or []}
    for req_ref in ("L1-000.first_party_evidence", "L1-007.value", "L1-901.value", "L1-903.value"):
        if req_ref not in l4_910_reads:
            errors.append(f"L4-910 missing read {req_ref}")

    l6_901_props = (((by_id.get("L6-901") or {}).get("output_contract") or {}).get("json_schema") or {}).get("properties") or {}
    if "enum" in (l6_901_props.get("rendered_html_available") or {}):
        errors.append("L6-901 rendered_html_available still locked to enum [false]")
    if "python_stdlib_ssr_builder" not in ((l6_901_props.get("execution_tool") or {}).get("enum") or []):
        errors.append("L6-901 execution_tool enum missing python_stdlib_ssr_builder")

    for l6_fid in ("L6-502", "L6-515"):
        reads_map = {r["ref"]: r["required"] for r in (by_id.get(l6_fid, {}).get("input_contract") or {}).get("reads") or []}
        if reads_map.get("L5-902.items") is not False:
            errors.append(f"{l6_fid}: L5-902.items must be required=False for Phase 1 defer_media=true")

    l6_502_reads = {r["ref"] for r in (by_id.get("L6-502", {}).get("input_contract") or {}).get("reads") or []}
    for req_ref in ("L1-901.value", "L1-007.value"):
        if req_ref not in l6_502_reads:
            errors.append(f"L6-502 missing read {req_ref}")

    for img_fid in ("L5-902", "L5-905"):
        iprops = (
            (((by_id.get(img_fid) or {}).get("output_contract") or {}).get("json_schema") or {})
            .get("properties", {})
            .get("items", {})
            .get("items", {})
            .get("properties", {})
        )
        if "width" not in iprops or "height" not in iprops:
            errors.append(f"{img_fid} items.properties missing explicit width/height")

    l5_909_iprops = (
        (((by_id.get("L5-909") or {}).get("output_contract") or {}).get("json_schema") or {})
        .get("properties", {})
        .get("items", {})
        .get("items", {})
        .get("properties", {})
    )
    if "continuity_seed" not in l5_909_iprops or "prompt" not in l5_909_iprops:
        errors.append("L5-909 items.properties missing continuity_seed or prompt")

    l5_911_iprops = (
        (((by_id.get("L5-911") or {}).get("output_contract") or {}).get("json_schema") or {})
        .get("properties", {})
        .get("items", {})
        .get("items", {})
        .get("properties", {})
    )
    if "fish_audio_parameters" not in l5_911_iprops:
        errors.append("L5-911 items.properties missing fish_audio_parameters")

    l5_912_props = (((by_id.get("L5-912") or {}).get("output_contract") or {}).get("json_schema") or {}).get("properties") or {}
    for aud_k in ("integrated_loudness_lufs", "true_peak_dbtp", "sidechain_ducking_db"):
        if aud_k not in l5_912_props:
            errors.append(f"L5-912 properties missing {aud_k}")

    l5_913_reads = {r["ref"] for r in (by_id.get("L5-913", {}).get("input_contract") or {}).get("reads") or []}
    if "L5-908.items" not in l5_913_reads:
        errors.append("L5-913 reads missing L5-908.items")

    for eng_id, eng in ((spec.get("external_runtime_routing_config") or {}).get("render_engines") or {}).items():
        if not isinstance(eng, dict) or not eng.get("provider"):
            errors.append(f"render_engines[{eng_id}] missing registered provider")

    if (spec.get("excel_workbook_63col_schema") or {}).get("cell_unwraps_envelope_value") is not True:
        errors.append("excel_workbook_63col_schema missing cell_unwraps_envelope_value=True")

    rt_cfg = spec.get("runtime_and_self_improvement_configurations") or {}
    slots = (rt_cfg.get("five_vendor_escalation_council_config") or {}).get("vendor_slot_env_bindings")
    if slots != VENDOR_NEUTRAL_COUNCIL_ENV_SLOTS:
        errors.append(f"vendor_slot_env_bindings mismatch: {slots}")

    sched_routes = {
        j.get("job_name"): j.get("route")
        for j in (rt_cfg.get("cloud_scheduler_15m_jobs") or [])
        if isinstance(j, dict)
    }
    if sched_routes.get("seo-waterfall-v2-health-15m") != "/v2/provider-circuit-status":
        errors.append(f"health-15m route mismatch: {sched_routes.get('seo-waterfall-v2-health-15m')}")

    total_tokens = sum(len(c.get("upstream_left_to_right_tokens") or []) for c in cols)
    total_reads = sum(len((c.get("input_contract") or {}).get("reads") or []) for c in cols)
    audit = spec.get("wiring_verification_audit") or {}
    if total_tokens != 267 or audit.get("total_nested_left_to_right_row_refs") != 267:
        errors.append(f"Expected 267 row tokens, got computed={total_tokens} audit={audit.get('total_nested_left_to_right_row_refs')}")
    if total_reads != 299 or audit.get("total_input_contract_reads") != 299:
        errors.append(f"Expected 299 input_contract.reads, got computed={total_reads} audit={audit.get('total_input_contract_reads')}")

    if spec.get("spec_revision") != "v4.8.17":
        errors.append(f"root.spec_revision mismatch: {spec.get('spec_revision')}")
    rrm_v = spec.get("release_revision_manifest")
    if not isinstance(rrm_v, dict):
        errors.append("release_revision_manifest missing")
    else:
        if rrm_v.get("spec_revision") != "v4.8.17":
            errors.append(f"release_revision_manifest.spec_revision mismatch: {rrm_v.get('spec_revision')}")
        if rrm_v.get("released_at_utc") != "2026-12-29T18:03:00Z":
            errors.append(f"release_revision_manifest.released_at_utc mismatch: {rrm_v.get('released_at_utc')}")
        if rrm_v.get("primary_region") != "europe-west2":
            errors.append(f"release_revision_manifest.primary_region mismatch: {rrm_v.get('primary_region')}")
        dep_v = rrm_v.get("deployed_cloud_run_revisions")
        if isinstance(dep_v, dict):
            runner_v = dep_v.get("seo-waterfall-v2-runner") or {}
            if runner_v.get("latest_ready_revision") != "seo-waterfall-v2-runner-00024-2n2":
                errors.append(f"waterfall runner revision mismatch: {runner_v.get('latest_ready_revision')}")
            if runner_v.get("image_digest") != "sha256:770d104a5c25b6fa43bd3646fe4cd1b22d1d62849e013fef61d164f9d662755c":
                errors.append(f"waterfall runner image_digest mismatch: {runner_v.get('image_digest')}")
            ss_api_v = dep_v.get("search-silo-api") or {}
            if ss_api_v.get("latest_ready_revision") != "search-silo-api-00049-zlg":
                errors.append(f"search-silo-api revision mismatch: {ss_api_v.get('latest_ready_revision')}")
            if ss_api_v.get("image_digest") != "sha256:bf11456fa1ec77e6f8c2c14d9b1a40c609680590f7bf1333f736036d690d0e41":
                errors.append(f"search-silo-api image_digest mismatch: {ss_api_v.get('image_digest')}")
        bm_v = rrm_v.get("verified_production_benchmark")
        if not isinstance(bm_v, dict):
            errors.append("release_revision_manifest.verified_production_benchmark missing")
        else:
            if bm_v.get("completed_columns") != "46/46":
                errors.append(f"benchmark completed_columns mismatch: {bm_v.get('completed_columns')}")
            if "text-only" not in str(bm_v.get("phase_scope") or "").lower():
                errors.append(f"benchmark phase_scope missing text-only: {bm_v.get('phase_scope')}")
            if bm_v.get("live_artifact_persisted") is not False:
                errors.append(f"benchmark live_artifact_persisted must be false: {bm_v.get('live_artifact_persisted')}")
            prov = str(bm_v.get("artifact_provenance") or "")
            if "dry_run" not in prov or "five_model_council_selfcheck_report.json" not in prov:
                errors.append(f"benchmark artifact_provenance missing dry-run disclosure: {prov}")

    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Patch and strictly validate Enterprise Waterfall v4.8.17 spec JSON.")
    ap.add_argument("--input", help="Input JSON spec path.")
    ap.add_argument("--output", help="Optional output JSON spec path (defaults to --input when patching).")
    ap.add_argument("--path", action="append", help="Additional target JSON path(s) to patch/validate.")
    ap.add_argument("--sync-contracts", action="store_true", help="Also sync waterfall-contracts/contracts/L1,L4,L5,L6.json.")
    ap.add_argument("--check-only", action="store_true", help="Verify pending_changes=0 and errors=0 without writing.")
    args = ap.parse_args(argv)

    if args.sync_contracts and not args.check_only:
        synced = sync_stage_contracts_v4_8_17()
        for sp in synced:
            print(f"[SYNCED CONTRACT] {sp}")

    targets: list[tuple[Path, Path]] = []
    if args.input:
        in_p = Path(args.input)
        out_p = Path(args.output) if args.output else in_p
        targets.append((in_p, out_p))
    for p_str in args.path or []:
        p = Path(p_str)
        targets.append((p, p))
    if not targets:
        defaults = [
            EDIR / "full_v3_clean_60col_production_spec.json",
            EDIR / "full_235_columns_recheck_bundle_v2_7.json",
            REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json",
            REPO_ROOT / "full_enterprise_waterfall_v4_8_17_complete_review.json",
        ]
        for dp in defaults:
            if dp.is_file():
                targets.append((dp, dp))

    if not targets:
        print("ERROR: no target JSON files found", file=sys.stderr)
        return 1

    any_err = False
    for in_path, out_path in targets:
        spec = json.loads(in_path.read_text(encoding="utf-8"))
        patched, changes = apply_v4_8_17_patches(spec)
        repatched, second_changes = apply_v4_8_17_patches(patched)
        if second_changes or repatched != patched:
            print(f"[FAIL] {in_path}: non-idempotent patch ({second_changes})", file=sys.stderr)
            any_err = True
            continue

        if args.check_only:
            errs = validate_v4_8_17_spec(spec)
            ok = (len(changes) == 0) and (len(errs) == 0)
            print(f"[{'PASS' if ok else 'FAIL'}] {in_path} (check-only) | pending_changes={len(changes)} | errors={len(errs)}")
            for c in changes:
                print(f"  pending: {c}")
            for e in errs:
                print(f"  ERROR: {e}", file=sys.stderr)
            if not ok:
                any_err = True
            continue

        errs = validate_v4_8_17_spec(patched)
        raw = json.dumps(patched, indent=2, ensure_ascii=False).encode("utf-8")
        if not errs:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(raw)
        sha = hashlib.sha256(raw).hexdigest()
        print(
            f"[{'PASS' if not errs else 'FAIL'}] {out_path} | applied_changes={len(changes)} | "
            f"errors={len(errs)} | bytes={len(raw)} | sha256={sha}"
        )
        for e in errs:
            print(f"  ERROR: {e}", file=sys.stderr)
        if errs:
            any_err = True

    return 1 if any_err else 0


if __name__ == "__main__":
    raise SystemExit(main())
