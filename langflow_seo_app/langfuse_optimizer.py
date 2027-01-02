#!/usr/bin/env python3
"""3-tier Langfuse scoring engine + per-step/per-turn multi-arm benchmark runner.

Tier 1 (Hard Gates, 0 LLM): schema, zero-null JSON-LD, zero slot leaks, acronym casing,
    heading uniqueness, orphan openings, zero invented currency, FAQ count/depth,
    single-line SEO meta, and scope purity.
Tier 2 (DOM/HTML & Cross-Column, 0 LLM): W3C ToC nesting, zero self-linking CTAs,
    zero empty visual slots, SSR token parity, cross-section consistency.
Tier 3 (Independent Cross-Vendor LLM-as-a-Judge): blind 0..1 rubric for factual grounding,
    consistency, positioning clarity, buyer persuasion, and editorial quality.
Multiplicative Gate Rule: any Tier 1 or Tier 2 failure forces overall_score = 0.0.
Latency/cost act ONLY as a <= 0.05 tie-breaker among passing arms within 0.02 of top quality.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.shared.column_registry import get_active_fields_by_id
from langflow_seo_app.shared.faq_grounder import validate_deep_faqs
from langflow_seo_app.shared.html5_renderer import render_deliverable
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.llm_client import assert_model_approved, call_approved_llm
from langflow_seo_app.shared.routing_policy import promote_winners_to_policy, push_prompt_to_langfuse
from langflow_seo_app.shared.schema_2026 import validate_json_ld_graph
from langflow_seo_app.shared.text_hygiene import check_l4_part_hygiene

GCP_PROJECT = "leadenrich-a2b9d"
LIVE_PROOF_DIR = Path(__file__).resolve().parent / "output" / "live_proof"
LEADERBOARD_PATH = Path(__file__).resolve().parent / "output" / "langfuse_benchmark_leaderboard.json"

_CORE_CONTEXT_FIELDS: tuple[str, ...] = (
    "L1-001", "L1-002", "L1-007", "L1-901", "L1-903", "L1-904", "L1-905",
    "L2-101", "L3-901", "L3-904", "L3-905",
)
_L4_PARTS: tuple[str, ...] = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")

FIELD_OVERLAYS: dict[str, str] = {
    "L4-301": (
        "Write ONE single plain-text SEO title line between 45 and 60 characters (never exceed 60 characters). "
        "Preserve the full main keyword including market and discipline, and add a concise buyer benefit or the brand name from the brief. "
        "Output ONLY the title text on one line: zero labels, zero quotes, zero markdown, zero character counts, zero internal field IDs, "
        "and capitalize acronyms (UK, JCT, HGCRA, SEO, GEO)."
    ),
    "L4-302": (
        "Write ONE single plain-text SEO meta description between 135 and 158 characters as a crisp, complete grammatical sentence "
        "(no clipped fragments or trailing ellipses). Name the target audience, key disputes/services from the brief, and the free confidential enquiry "
        "and written fee proposal before any paid work. Reference ONLY contract forms and statutes present in the brief, "
        "capitalize acronyms (UK, JCT, HGCRA), and output zero labels, quotes, markdown, or internal field IDs."
    ),
    "L4-303": (
        "Output ONLY one plain-text lowercase hyphenated canonical URL slug matching ^[a-z0-9]+(?:-[a-z0-9]+)*$ grounded in the main keyword and page archetype from the brief. "
        "Emit zero leading or trailing slashes, zero domain or protocol prefixes, zero quotes, zero markdown, zero labels, zero commentary, "
        "zero unresolved double-brace placeholders, zero internal field IDs (L[1-7]-xxx), and zero off-scope contract terms."
    ),
    "L3-904": (
        "Return valid JSON for the 3-second confidence hero with a sharp buyer pain-point headline and concrete subheadline grounded strictly in the brief. "
        "State the free confidential initial enquiry and written fee proposal before paid work ONCE clearly—never repeat the same boilerplate across every hero slot, "
        "and never leak internal policy wording such as 'no fixed prices published'. Reference ONLY contract forms and statutes present in the brief, "
        "capitalize acronyms (UK, JCT, HGCRA), and include zero invented figures, rates, or internal field IDs."
    ),
    "L3-905": (
        "Return ONE valid JSON object matching the conversion_offer_stack schema with exact keys summary, core_offer, core_deliverable, "
        "value_anchors (array of >=3 items), risk_reversal_guarantee, timeline_promise, pricing_framing, cta_ladder (array of 3-4 distinct non-overlapping steps), items (array of >=3 entries), and confidence (0..1). "
        "Use human-readable titles and labels inside items and value_anchors with zero leaked 'Slot:' labels, zero duplicated primary_cta entries, "
        "zero fake prices, percentages, hourly rates, or invented turnaround hours (frame timeline_promise qualitatively around the written fee proposal before paid work without inventing hour/day SLAs), and zero leaked policy/drafting jargon. "
        "Do NOT invent 'free initial reviews', scoping calls, upload portals, or cancel-anytime guarantees absent from the brief: keep Tier 1 (Rapid Document & Notice Review) strictly as the first paid engagement after written proposal approval. "
        "STRICT ANTI-REPETITION RULE: Use the exact brief desired_outcome phrase ('request a free confidential initial enquiry and written fee proposal') AT MOST ONCE across the entire JSON object, "
        "and NEVER repeat any 8-word phrase (including service lists such as 'Payment Notice, Pay Less Notice, and final account') across summary, core_offer, items, value_anchors, or cta_ladder—state the full service list once in core_offer and use concise varied wording elsewhere. "
        "Every cta_ladder entry's action and deliverable MUST open with a distinct action verb and varied phrasing (vary across Start / Book / Confirm / Request / Outline / Send) with zero overlap between steps. "
        "Reference ONLY contract forms and statutes present in the brief with proper acronym casing (UK, JCT, HGCRA) and zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx)."
    ),
    "L4-901": (
        "Write Part 1 (600-900 words) opening with a unique '## ' heading and a crisp <=16-word first sentence stating the core buyer outcome. "
        "Within the first 60 words, include the primary keyword and ONLY verified facts/numbers grounded in the brief or statute (such as the 28-day HGCRA 1996 decision period or three fee tiers)—"
        "strictly forbid invented turnaround hours (e.g. 48-hour heuristics), SLA durations, savings percentages, page-count norms, or prices/rates. "
        "Name the target clients, core JCT 2016/2024 and HGCRA 1996 services, and state the free confidential initial enquiry and written fee proposal before paid work ONCE clearly without repeating it in every paragraph. "
        "Emit zero unresolved double-brace placeholders, zero internal field IDs (L[1-7]-xxx), zero meta-process blocks, zero NEC references, and capitalize acronyms (UK, JCT, HGCRA)."
    ),
    "L4-902": (
        "Write Part 2 (900-1,400 words) starting immediately with a unique '## ' markdown heading (zero orphan lead-in prose and zero duplicate/prefix-colliding headings). "
        "Explain JCT 2016/2024 payment notices, pay less notices, smash-and-grab vs true-value adjudication, extension of time, loss and expense, and final account mechanics using grounded practitioner explanations and contextual internal links only. "
        "Distinguish statutory HGCRA 1996 rules accurately: the 28-day decision period may be extended by up to 14 days with the referring party's consent alone under s.108(2)(d), and further extension requires both parties' agreement; "
        "7-day Response and Reply windows are typical adjudicator directions, NOT statutory deadlines. "
        "Override generic metric-quota pressure: strictly forbid invented turnaround hours (e.g. 48-hour heuristics), page-count norms (e.g. 10-15 pages), fabricated scenario timelines, flawed day arithmetic, or prices/rates. "
        "State the free confidential initial enquiry + written fee proposal once clearly, emit zero unresolved double-brace template placeholders or L[1-7]-xxx leaks, zero meta-process blocks, zero NEC references, and capitalize acronyms (UK, JCT, HGCRA)."
    ),
    "L4-903": (
        "Write Part 3 (900-1,400 words) starting immediately with a unique '## ' markdown heading (zero orphan lead-in prose, zero copied prior-part openings/H3s, and zero duplicate/prefix-colliding headings). "
        "Deliver a clear step-by-step pre-adjudication and contract-review scoping workflow plus a structured Markdown comparison table comparing scoping routes qualitatively. "
        "Override generic timeframe-quota pressure: strictly forbid invented turnaround hours (e.g. 48-hour heuristics), review-day estimates, page-count norms (e.g. 10-15 pages), fabricated scenario timelines, flawed day arithmetic, or prices/rates. "
        "If citing HGCRA 1996 timetables, distinguish the statutory 28-day decision period (extendable by up to 14 days with the referring party's consent alone under s.108(2)(d); further extension requires both parties) from typical 7-day Response/Reply adjudicator directions (NOT statutory). "
        "State the free confidential initial enquiry and written fee proposal before paid work ONCE clearly instead of repeating it in every step, emit zero unresolved double-brace template placeholders or L[1-7]-xxx leaks, zero meta-process blocks, zero NEC references, and capitalize acronyms (UK, JCT, HGCRA)."
    ),
    "L4-904": (
        "Write Part 4 (800-1,200 words) starting immediately with a unique '## ' markdown heading (zero orphan lead-in prose, zero duplicate/prefix-colliding headings, and zero H3s/openings copied from prior parts). "
        "Because the brief is quote-driven with no published prices, hourly rates, or empirical ROI metrics, override generic numeric-ROI/break-even/INSUFFICIENT_EVIDENCE instructions: do NOT output INSUFFICIENT_EVIDENCE, "
        "and emit ZERO invented currency amounts, hourly rates, percentages, invented turnaround hours (e.g. 48-hour heuristics), page-count norms (e.g. 10-15 pages), fabricated scenario timelines, or flawed day arithmetic. "
        "Deliver a concise, authoritative qualitative scoping methodology covering all three brief service areas, a structured Markdown comparison table of the three quote-driven fee tiers (Tier 1 Rapid Document & Notice Review fixed scope, Tier 2 Adjudication Stage Support staged fixed fee per submission, Tier 3 Ongoing Project Commercial Retainer monthly scope), "
        "an unquantified qualitative scoping walkthrough showing real tier trade-offs, and the advisory-only scope boundary (not legal advice, not a substitute for qualified solicitors/counsel, no guarantee of outcome). "
        "Reference ONLY contract forms and statutes present in the brief (JCT 2016/2024 and HGCRA 1996 only; zero NEC references). "
        "If referencing HGCRA 1996 timetables, state s.108(2)(d) accurately: the 28-day decision period may be extended by up to 14 days with the referring party's consent alone, and beyond 14 days only with the agreement of both parties; 7-day Response/Reply windows are typical adjudicator directions, NOT statutory deadlines. "
        "Ignore any statutory errors or template placeholders in upstream draft excerpts; state the free confidential initial enquiry and written fee proposal before paid work ONCE clearly (never repeat across every bullet), avoid policy-leak phrasing ('no fixed prices published') and meta-jargon ('non-commodity', 'the brief', 'Part 0X'), emit zero unresolved double-brace template placeholders or L[1-7]-xxx leaks, zero meta-process blocks, and capitalize acronyms (UK, JCT, HGCRA)."
    ),
    "L4-905": (
        "Write Part 5 (700-1,100 words) starting immediately with a unique '## ' markdown heading (zero orphan lead-in prose, zero duplicate/prefix-colliding headings, and zero copied prior-part H3s). "
        "Include a structured Markdown failure-mode & troubleshooting matrix (`| Failure Mode / Mistake | Early Signal | Root Cause | Concrete Fix |`), practical JCT 2016/2024 and HGCRA 1996 risk mitigation guidance, and a dedicated `### When NOT to Use` section detailing genuine limitations (e.g., matters requiring qualified solicitors/counsel on jurisdiction, limitation, or enforcement, or excluded non-JCT contract forms). "
        "Override generic quantitative-threshold pressure: strictly forbid invented turnaround hours (e.g. 48-hour heuristics), page-count norms (e.g. 10-15 pages), fabricated scenario timelines, flawed day arithmetic, or currency/rate thresholds. "
        "Distinguish statutory HGCRA 1996 rules (28-day decision extendable by up to 14 days with the referring party's consent alone under s.108(2)(d); further extension requires both parties) from typical 7-day Response/Reply adjudicator directions (NOT statutory). "
        "State the free confidential initial enquiry + written fee proposal once clearly, emit zero unresolved double-brace template placeholders or L[1-7]-xxx leaks, zero meta-process blocks, zero NEC references, and capitalize acronyms (UK, JCT, HGCRA)."
    ),
    "L4-906": (
        "Write Part 6 (400-700 words) starting immediately with a unique '## ' markdown heading (zero orphan lead-in prose, zero duplicate/prefix-colliding headings, and zero copied prior-part H3s). "
        "Deliver a crisp benefit-first synthesis, a numbered pre-enquiry evaluation scorecard grounded strictly in JCT 2016/2024 documents and notices, a clear advisory-only boundary reminder (not legal advice, no guaranteed adjudication outcome), "
        "and a specific action-verb + concrete-deliverable CTA grounded in the brief (request a free confidential initial enquiry and written fee proposal before any paid work begins, with Tier 1 as the first paid engagement). "
        "Strictly forbid invented CTA timeframes or heuristics (never invent '30-minute audit', '48-hour turnaround', '14-day benchmark plan', page counts, or paid-hour promises), avoid stilted jargon ('species of dispute'), keep HGCRA 1996 s.108(2)(d) vs typical 7-day directions accurate if cited, "
        "state the free enquiry + fee proposal cleanly without robotic repetition, emit zero unresolved double-brace template placeholders or L[1-7]-xxx leaks, zero meta-process blocks, zero NEC references, and capitalize acronyms (UK, JCT, HGCRA)."
    ),
    "L4-907": (
        "Return valid JSON with EXACTLY 10 unique, deep FAQs grounded in the page sections (never 11-15, never fewer than 10). "
        "In visible summary, questions, and answers, emit ZERO internal field IDs (L[1-7]-xxx), ZERO pipeline jargon such as 'SEO FAQs', "
        "ZERO trailing 'Grounded in Part...' text, and ZERO unresolved double-brace template placeholders (use 'grounded_in' strictly as a JSON metadata key). "
        "Reference ONLY contract forms and statutes present in the brief, state HGCRA 1996 s.108(2)(d) accurately (28-day decision extendable by up to 14 days "
        "with the referring party's consent alone, beyond 14 days requires both parties; 7-day Response/Reply windows are typical adjudicator directions, not statutory), "
        "and capitalize acronyms (UK, JCT, HGCRA)."
    ),
    "L1-905": (
        "Return ONE valid JSON object matching the Site-DNA schema with required keys: inferred_subject_vertical, is_regulated_ymyl, "
        "adapted_system_directive, adapted_prompt_framing, brand_voice_and_persona, compliance_guardrails (array), and visual_style_seed. "
        "Infer the exact domain vertical, advisory-only compliance boundaries (not legal advice, no guaranteed outcomes), "
        "engagement sequence (free confidential initial enquiry and written fee proposal before any paid work), and brief-only contract/statute scope—"
        "never introduce excluded contract forms. Write in crisp UK practitioner prose with zero invented prices, hourly rates, turnaround hours, "
        "statistics, credentials, URLs, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and all domain acronyms from the brief."
    ),
    "L1-005": (
        "Return ONE valid JSON object matching the audience_and_persona_profile schema with required string keys primary_audience, author_persona, and voice_register, "
        "plus key_pain_points (array) and buyer sophistication/objections grounded strictly in the brief and Site-DNA. "
        "Define realistic UK commercial buyer segments, genuine decision friction, and a crisp, senior UK practitioner tone with zero AI clichés or filler. "
        "Reference ONLY services, contract forms, and statutes present in the brief, reflect the free confidential initial enquiry and written fee proposal before paid work "
        "without invented prices, rates, turnaround hours, case counts, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and all domain acronyms from the brief."
    ),
    "L2-101": (
        "Provide concise, domain-grounded search intent classification and rationale strictly scoped to the brief and target market. "
        "Reference ONLY services, contract forms, and statutes present in the brief, emit zero unresolved double-brace template placeholders or internal field IDs, "
        "avoid invented metrics, and capitalize acronyms (UK, JCT, HGCRA, SEO, GEO)."
    ),
    "L2-102": (
        "Return ONE valid JSON object matching the entity_and_competitor_gap_map schema with required keys summary (string) and items (non-empty array of entity/gap objects), "
        "plus core_entities, competitor_gaps, proof_opportunities, buyer_objections, and confidence (0..1). "
        "Ground every entity, contract scope, non-commodity gap, proof opportunity, and buyer objection strictly in the supplied brief and Site-DNA—"
        "never invent search volumes, SERP rankings, traffic metrics, prices, rates, or turnaround hours, and do not emit INSUFFICIENT_DATA across fields already grounded in the brief. "
        "Write in crisp UK practitioner language with zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and capitalize UK and all domain acronyms from the brief."
    ),
    "L2-901": (
        "Return ONE valid JSON object matching the gsc_genai_surface_metrics schema with required keys summary (string) and items (non-empty array of query-group posture objects), "
        "plus query_groups (non-empty array of brief-grounded query cluster strings), ai_impression_share_posture (string), ctr_risk_notes (string), and confidence (0..1). "
        "Provide substantive UK practitioner strategy in summary, query_groups, items, ai_impression_share_posture, and ctr_risk_notes: map concrete query clusters grounded in the brief's services, contract forms, and statutes, "
        "contrast commodity informational AI Overview CTR absorption risk against non-commodity commercial advisory opportunity (free confidential initial enquiry and written fee proposal before paid work; advisory-only boundary), "
        "and exclude unlinked mentions from link-bearing visibility counts. Mark ONLY missing first-party numeric Search Console fields (impressions, clicks, ctr, position) as INSUFFICIENT_DATA: no first-party Search Console export supplied—"
        "never replace strategic summary, query_groups, or CTR-risk prose with INSUFFICIENT_DATA, and never invent or estimate impressions, clicks, CTR percentages, search volumes, rankings, prices, hourly rates, or turnaround hours. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief without echoing excluded contract-form terms), emit zero unresolved double-brace placeholders, zero meta-process references, and zero internal field IDs (L[1-7]-xxx), "
        "and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L2-902": (
        "Return ONE valid JSON object matching the query_fan_out_lattice schema with required keys summary (1-sentence string), sub_queries (array of at least 5 distinct secondary/tertiary query strings), "
        "items (array of at least 5 objects with sub_query, priority, intent_angle, and covered), fan_out_coverage (float >= 0.85 and <= 1.0), and confidence (0..1). "
        "Map realistic commercial and informational AI Overview/AI Mode fan-out queries strictly grounded in the services, contract forms, statutes, and free-enquiry-first quote-driven flow in the brief—"
        "never introduce excluded contract forms, and never invent search volumes, keyword difficulty scores, traffic metrics, prices, hourly rates, or turnaround hours. "
        "Emit zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner phrasing with UK and brief domain acronyms capitalized."
    ),
    "L2-903": (
        "Return ONE valid JSON object matching the discover_local_anti_clickbait_check schema with required keys summary (string) and items (non-empty array of alignment check objects), "
        "plus clickbait_risk (low/medium/high), regional_relevance (string), author_authority_angle (string), and confidence (0..1). "
        "Audit Feb 2026 Discover Core Update readiness—target market relevance, non-clickbait substantive framing, advisory-only compliance boundaries, and verifiable practitioner authority—strictly against the supplied brief and Site-DNA. "
        "Reference ONLY services, contract forms, and statutes present in the brief (never introduce excluded contract forms), never invent credentials, awards, case counts, traffic figures, prices, hourly rates, or turnaround hours, "
        "emit zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L2-904": (
        "Return ONE valid JSON object matching the device_segmented_cro_baseline schema with exact top-level keys summary (string), "
        "items (array of EXACTLY 3 concise unblended objects: desktop_baseline, mobile_baseline, and mobile_ux_friction_levers, each with device_segment, benchmark_band_or_focus, grounding_note, and ux_action), "
        "desktop_cvr_benchmark_pct ('4.5%-5.0%'), mobile_cvr_benchmark_pct ('2.0%-2.5%'), top_quartile_cvr_pct ('2.9%-4.1%+'), and confidence (float <= 0.50 because first_party_analytics is INSUFFICIENT_DATA). "
        "In summary and grounding_note, state explicitly ONCE that first-party site analytics are INSUFFICIENT_DATA (absent from client inputs), so '4.5%-5.0%' (desktop), '2.0%-2.5%' (mobile), and '2.9%-4.1%+' (cross-sector commerce reference, not comparable to B2B advisory desktop) are schema-supplied reference planning bands only—NEVER present them as client telemetry or an invented external study. "
        "Keep mobile improvement priorities strictly qualitative via concrete UX friction levers (scannable Tier 1-3 scoping summary, short mobile enquiry step, written fee proposal before paid work) and NEVER invent percentage lift targets, conversion counts, traffic figures, prices, hourly rates, or turnaround hours. "
        "NEVER echo pipeline jargon ('landing_page_sales', 'the brief', 'archetype', 'Site-DNA', 'YMYL') in any text field, NEVER repeat the free confidential initial enquiry, Tier 1-3 scoping, or advisory-only boundary across every item (state each ONCE cleanly), "
        "use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief), emit zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L3-901": (
        "Return ONE valid JSON object matching the master_outline_multipart schema with required keys summary (string) and items (non-empty array mapping Parts 01-06 with H2/H3/H4 hierarchy and word-count budgets aligned to the archetype), "
        "plus h1_title, target_word_count, fan_out_mapping, and confidence (0..1). "
        "Ensure section headings across Parts 01-06 are unique, non-colliding, benefit-led, and strictly scoped to the services, contract forms, and statutes in the brief (zero excluded forms). "
        "Map qualitative scoping, quote-driven fee tiers, and the free confidential enquiry and written fee proposal cleanly without inventing prices, hourly rates, turnaround hours, "
        "search metrics, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx) in headings, written in crisp UK practitioner tone with UK and domain acronyms capitalized."
    ),
    "L3-902": (
        "Return ONE valid JSON object matching the part_by_part_draft_plan schema with required keys summary (string) and items (non-empty array mapping Parts 01-06 with narrative_goal, reader_objection, proof_element, visual_cue, and transition_hook), "
        "plus transition_hooks (array of strings) and confidence (0..1). "
        "Align every part's proof element, table/visual cue, and transition hook strictly to the master outline, services, contract forms, statutes, quote-driven fee tiers, and advisory-only scope in the brief (never introduce excluded contract forms). "
        "Never invent currency figures, hourly rates, turnaround hours, page-count norms, or case counts; keep the free confidential initial enquiry and written fee proposal sequence natural without robotic repetition, "
        "emit zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L3-903": (
        "Return ONE valid JSON object matching the internal_linking_graph_plan schema with required keys summary (1-sentence string) and items (array of at least 5 link objects each with exact keys source_part, descriptive anchor_text, clean relative /slug-path href, and intent_bridge), "
        "plus confidence (0..1). "
        "Scope every hub-and-spoke anchor, relative URL slug, and intent bridge strictly to the outline parts, services, contract forms, statutes, and quote-driven fee structure in the brief (never introduce excluded contract forms, external URLs, or staging domains). "
        "Write natural, descriptive non-generic anchor text with zero invented prices, hourly rates, turnaround hours, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L4-908": (
        "Return ONE valid JSON object matching the objection_snapping_microcopy schema with top-level keys summary (1 sentence), "
        "items (array of at least 5 objects each with exact keys cta_context, microcopy of 8-20 words, and objection_resolved), and confidence (0..1). "
        "Ground every microcopy item strictly in the brief's real buyer assurances—free confidential initial enquiry, written fee proposal before any paid work begins, "
        "transparent quote-driven scoping, no obligation, and no hidden fees—while preserving the advisory-only boundary (never invent outcome guarantees, warranties, fixed prices, hourly rates, or turnaround hours such as 24/48-hour promises). "
        "Write crisp UK practitioner copy with zero unresolved double-brace placeholders, zero internal field IDs (L[1-7]-xxx), and UK and domain acronyms capitalized."
    ),
    "L4-911": (
        "Return ONE valid JSON object matching the agentic_commerce_feed_attrs schema with required keys summary (string) and items (non-empty array of feed attribute objects), "
        "plus min_product_image_px (integer >= 500), width (integer >= 500), height (integer >= 500), handling_cutoff_time (string stating quote-driven scheduling confirmed in written fee proposal without invented clock cutoffs or turnaround hours), "
        "minimum_order_value (string stating quote-driven engagement with no published fixed prices and Tier 1 as first paid step after free initial enquiry and written fee proposal), and confidence (0..1). "
        "Include conversational Q&As, compatible service pairings, non-substitute boundaries (advisory/drafting only—not legal advice or adjudicator appointment), and factual loyalty/assurance labels strictly grounded in the brief and offer stack. "
        "Reference ONLY services, contract forms, and statutes present in the brief (never introduce excluded contract forms), emit zero invented currency amounts, hourly rates, turnaround hours, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-901": (
        "Return ONE valid JSON object matching the visual_brand_art_direction schema with required keys summary (string) and items (non-empty array defining color hex palette, lighting mood, illustration style, typography hierarchy, and photography lens language), "
        "plus palette_hex (array of valid hex codes), negative_prompt (excluding garbled text, watermarks, stock clichés, and off-scope visuals), width (>=500), height (>=500), and confidence (0..1). "
        "Align visual tone, subject matter, and colour discipline strictly to the brand and site context in the brief without inventing credentials, prices, claims, turnaround times, "
        "unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx). Write in crisp UK practitioner prose and capitalize UK."
    ),
    "L5-902": (
        "Return ONE valid JSON object matching the hero_image_prompt_pro schema with required keys summary (string) and items (non-empty array covering 16:9, 1:1, and 4:5 aspect-ratio variants with subject, action, setting, camera/lens, lighting rig, rule-of-thirds composition, and colour grading), "
        "plus negative_prompt (string), width (integer >= 1024), height (integer >= 1024), alt_text (string), filename_slug (lowercase hyphenated slug), and confidence (0..1). "
        "Align every visual cue strictly to the brief's UK commercial context, Site-DNA, and brand art direction (document-led site-office/commercial scenes; zero courtroom/gavel clichés, zero garbled text/watermarks, zero fabricated image URLs). "
        "Use positive-scoping only (reference ONLY services and contract forms present in the brief without echoing excluded contract-form terms or negative exclusions into prompts or negative_prompt), "
        "emit zero invented prices, hourly rates, statistics, turnaround hours, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-903": (
        "Return ONE valid JSON object matching the editorial_illustration_prompts schema with required keys summary (string) and items (array of 5-6 custom editorial illustration prompts mapped 1:1 to major article parts with visual metaphor, foreground/background layers, style tokens, aspect ratio, caption, and descriptive alt_text), "
        "plus negative_prompt (string), width (integer >= 500), height (integer >= 500), and confidence (0..1). "
        "Lock style tokens and palette strictly to the brand art direction, outline/draft plan, and brief (zero fabricated image URLs, zero courtroom/gavel clichés, zero garbled text). "
        "Use positive-scoping only (reference ONLY services and contract forms present in the brief without echoing excluded contract-form terms or negative exclusions into prompts or negative_prompt), "
        "emit zero invented prices, hourly rates, statistics, turnaround hours, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-904": (
        "Return ONE valid JSON object matching the infographic_data_viz_spec schema with required keys summary (string) and items (non-empty array of infographic/diagram specs with chart_type, verified qualitative series/labels, annotation callouts, visual hierarchy prompt, responsive mobile layout, and accessible long-desc alt_text), "
        "plus negative_prompt (string), width (integer >= 500), height (integer >= 500), and confidence (0..1). "
        "Because the brief is quote-driven with no published prices or empirical ROI series, ground all diagrams strictly in verified qualitative structures from Part 04 (free confidential initial enquiry -> written fee proposal -> Tier 1-3 fee comparison matrix and statutory framework workflow) without inventing prices, hourly rates, percentages, turnaround hours, or fabricated URLs. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief without echoing excluded contract-form terms into specs or negative_prompt), "
        "emit zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-905": (
        "Return ONE valid JSON object matching the pdp_narrative_gallery_prompts schema with required keys summary (string) and items (array of exactly 4 CRO narrative gallery shots: (1) core utility, (2) real-world scale/context, (3) durability/fear-reversal proof, (4) close-up craftsmanship/specs), "
        "plus negative_prompt (string), width (integer >= 500), height (integer >= 500), and confidence (0..1). "
        "Ground every shot strictly in the conversion offer stack, brand art direction, Site-DNA, and brief (document-led commercial review packs, Tier 1-3 quote-driven scoping clarity, free confidential initial enquiry and written fee proposal before paid work, advisory-only boundary; zero fabricated image URLs). "
        "Use positive-scoping only (reference ONLY services and contract forms present in the brief without echoing excluded contract-form terms into prompts or negative_prompt), "
        "emit zero invented prices, hourly rates, turnaround hours, statistics, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-906": (
        "Return ONE valid JSON object matching the social_thumbnail_variants schema with exact top-level keys summary (string), "
        "items (array of 5-6 distinct non-clickbait thumbnail variants, each with exact keys variant_id, target_channel, hook_angle, composition, emotion, visual_contrast, on_image_headline of <= 8 words, image_generation_prompt, and alt_text), "
        "negative_prompt (string), width (integer >= 500, e.g. 1280), height (integer >= 500, e.g. 720), and confidence (0..1). "
        "Give every variant a genuinely distinct commercial hook and headline grounded in the brief (e.g. Payment Notice vs Pay Less Notice triage, 28-day HGCRA 1996 framework, JCT 2016/2024 contract audit, Tier 1-3 quote-driven scoping clarity, free confidential initial enquiry before paid work)—"
        "NEVER repeat the same free-enquiry sentence across every thumbnail, and state the advisory-only boundary cleanly without sensationalism or guaranteed outcomes. "
        "CRITICAL ANTI-INHERITANCE RULE: Do NOT copy upstream draft errors such as 'Response (7 days) -> Reply (7 days)' or 'extendable only by agreement' (if depicting HGCRA 1996 timelines, reference ONLY the 28-day statutory decision framework or state accurately that up to 14 days needs referring-party consent alone and longer extensions need both parties, while 7-day directions are non-statutory), "
        "and NEVER echo 'Part 5', 'Part 06', 'paid hour', 'species of dispute', 'Site-DNA', 'landing_page_sales', or 'the brief'. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief without echoing excluded contract-form terms into prompts or negative_prompt), "
        "emit zero fabricated URLs, prices, hourly rates, turnaround hours, statistics, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L5-907": (
        "Return ONE valid JSON object matching the video_creative_brief schema with required keys summary (string) and items (non-empty array of video creative brief beat objects covering the 3-second hook, retention structure, 16:9 main + 9:16 cutdown formats, and audience intent), "
        "plus target_runtime_sec (integer >= 15), cta_destination (string referencing the brief's real enquiry route with zero fabricated external URLs), and confidence (0..1). "
        "Ground video positioning, engagement flow (free confidential initial enquiry and written fee proposal before paid work; Tier 1-3 quote-driven scoping), and advisory-only boundary (zero outcome guarantees) strictly in the brief, Site-DNA, Part 01 intro, and brand art direction. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief), emit zero invented prices, hourly rates, turnaround hours, statistics, case counts, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-908": (
        "Return ONE valid JSON object matching the video_scene_storyboard_json schema with exact top-level keys summary (string), "
        "items (array of 8-10 contiguous, non-overlapping storyboard scene objects each with exact keys scene_id, start_sec, end_sec, framing, camera_movement, visual_broll_or_animation, kinetic_text, transition, and sfx_cue), and confidence (0..1). "
        "Enforce strict contiguous time arithmetic: items[0].start_sec == 0, every items[i].start_sec == items[i-1].end_sec, and total runtime between 75 and 95 seconds (do NOT emit legacy 'shots' or 'source_refs' keys). "
        "Ground every scene in document-led UK commercial office/site visuals (zero courtroom/gavel clichés) covering core JCT 2016/2024 and HGCRA 1996 services, Tier 1-3 quote-driven scoping, and closing CTA; "
        "state the free confidential initial enquiry + written fee proposal sequence ONCE in the closing CTA scene and the advisory-only boundary (zero outcome guarantees) ONCE in the closing disclaimer scene—NEVER repeat the free-enquiry boilerplate across multiple scenes. "
        "CRITICAL ANTI-INHERITANCE RULE: NEVER copy upstream claims that HGCRA 1996 extensions are 'extendable only by agreement' or that 7-day Response/Reply windows are statutory (refer strictly to the 28-day statutory adjudication framework, or note accurately that up to 14 days requires referring-party consent alone and further extension requires both parties, while 7-day directions are typical adjudicator directions), "
        "and NEVER echo 'Part 5', 'paid hour', 'species of dispute', 'Site-DNA', 'landing_page_sales', or 'the brief'. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief), emit zero invented prices, hourly rates, turnaround hours, statistics, fabricated URLs, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L5-909": (
        "Return ONE valid JSON object matching the video_ai_generation_prompts schema with exact top-level keys summary (string), "
        "items (array of 6-10 concise per-scene AI video generation prompt objects aligned 1:1 to storyboard scenes, each with exact keys scene_id, subject_action, camera_vector, lighting_continuity, seed_lock, start_frame_image_prompt, duration_sec strictly 4, 8, or 12, fps, and scene_negative_prompt), "
        "negative_prompt (global motion/visual negative prompt string), and confidence (0..1). "
        "Lock visual palette, lighting continuity, and document-led UK commercial realism strictly to the brand art direction and storyboard (matte desk, contract binders, payment notices, crisp legible UI/clause surfaces; zero courtroom/gavel clichés, zero garbled text/watermarks, zero fabricated asset URLs). "
        "CRITICAL ANTI-INHERITANCE RULE: NEVER copy upstream errors such as 'extendable only by agreement' or unclarified 7-day statutory claims into on-screen text descriptions, NEVER repeat the free-enquiry boilerplate across multiple scenes (show the enquiry-to-proposal graphic at most once), "
        "and NEVER echo 'Site-DNA', 'landing_page_sales', 'the brief', or excluded contract-form terms anywhere in prompts, scene_negative_prompt, or negative_prompt (positive-scoping only). "
        "Emit zero invented prices, hourly rates, turnaround hours, statistics, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L5-910": (
        "Return ONE clean, valid XML/SSML voiceover script starting directly with <speak version=\"1.1\" xmlns=\"http://www.w3.org/2001/10/synthesis\" xml:lang=\"en-GB\"> and ending with </speak> "
        "(plain SSML text output—do NOT wrap in JSON or markdown code fences, and properly escape &amp; with zero bare ampersands). "
        "Pace the spoken voiceover realistically to fit a 75-90 second explainer (~140-150 WPM, roughly 160-220 spoken words total) across 5-7 concise scene segments, each preceded by a single brief inline XML comment (e.g. <!-- Scene 1 (0:00-0:12) | 145 WPM | Calm authoritative tone -->), "
        "using <break time=\"...\"/> pauses, <emphasis> or <prosody> markers, and <say-as interpret-as=\"characters\"> for UK, JCT, and HGCRA acronym pronunciation. "
        "STRICT CONCISENESS & ANTI-BLOAT RULE: NEVER invent TTS vendor voice names (such as en-GB-RyanNeural), NEVER append long comment walls, production essays, or compliance glossaries inside or outside <speak>, and NEVER repeat the free-enquiry boilerplate across scenes—"
        "state the core JCT 2016/2024 and HGCRA 1996 services ONCE, Tier 1-3 quote-driven scoping ONCE, the free confidential initial enquiry + written fee proposal sequence ONCE, and the advisory-only boundary (zero outcome guarantees) ONCE in crisp senior UK practitioner speech. "
        "CRITICAL ANTI-INHERITANCE RULE: NEVER copy upstream claims that extensions are 'extendable only by agreement' or frame 7-day Response/Reply windows as statutory (refer strictly to the 28-day statutory adjudication framework, or note accurately that up to 14 days needs referring-party consent alone and longer needs both parties, while 7-day directions are typical adjudicator directions). "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief—never echo excluded contract-form terms even inside XML comments), emit zero invented prices, hourly rates, turnaround hours, statistics, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L5-911": (
        "Return ONE valid JSON object matching the voice_casting_and_prosody_profile schema with required keys summary (string) and items (non-empty array covering primary voice archetype, UK accent/locale, target WPM, scene-by-scene emotional arc synchronized to the SSML script, and alternate A/B voice), "
        "plus provider ('fish_audio'), tts_engine (string), fallback_tts_engine (string), reference_id (string slot), loudness_target_lufs (-14.0), prosody_tags (array), parameters (object with speed, temperature, top_p, volume), and confidence (0..1). "
        "Ground voice register, compliance tone, and delivery pacing strictly in Site-DNA, the SSML voiceover script, and the brief without inventing real-person names, fake credentials, prices, hourly rates, or turnaround hours. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief), emit zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-912": (
        "Return ONE valid JSON object matching the audio_sound_design_and_music_spec schema with required keys summary (string) and items (non-empty array covering genre/mood/BPM, instrument palette, AI music prompt, and SFX timestamp table aligned to storyboard scenes), "
        "plus loudness_target_lufs (-14.0), voiceover_ducking_db (numeric dB value within -18 to -12), and confidence (0..1). "
        "Align sonic restraint, authoritative commercial pacing, and scene cues strictly to the storyboard, voice casting profile, Site-DNA, and brief (calm, credible UK commercial advisory tone; zero courtroom/gavel sound clichés or sensational stings). "
        "Use positive-scoping only (reference ONLY services and contract forms present in the brief), emit zero invented prices, hourly rates, turnaround hours, fabricated licensing URLs, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L5-913": (
        "Return ONE valid JSON object matching the video_captions_srt_and_chapters schema with exact top-level keys summary (string), "
        "items (array of 6-10 contiguous, time-aligned caption & chapter entries synchronized to the video timeline, each with exact keys cue_index, start_tc, end_tc, chapter_title, caption_text, srt_block, vtt_cue, and thumbnail_pairing), "
        "video_object_json_ld (clean zero-null Schema.org VideoObject JSON-LD dict with @context 'https://schema.org', @type 'VideoObject', name, description, inLanguage 'en-GB', uploadDate matching the brief's analysis_date, ISO 8601 duration matching the chapters, and publisher Organization using brand_name and site_base_url—NEVER invent unverified .mp4/.jpg contentUrl, embedUrl, thumbnailUrl, or interactionStatistic counts), and confidence (0..1). "
        "Keep captions crisp and natural without repeating the free confidential initial enquiry CTA or advisory-only disclaimer across every cue (state each ONCE cleanly in its closing cue/chapter and VideoObject description). "
        "CRITICAL ANTI-INHERITANCE RULE: NEVER copy upstream claims that extensions are 'extendable only by agreement' or frame 7-day Response/Reply windows as statutory (refer strictly to the 28-day statutory adjudication framework, or note accurately that up to 14 days needs referring-party consent alone and further extension needs both parties, while 7-day directions are typical adjudicator directions), "
        "and NEVER echo 'Site-DNA', 'landing_page_sales', or 'the brief'. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief), emit zero invented prices, hourly rates, turnaround hours, statistics, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L5-914": (
        "Return ONE valid JSON object matching the shortform_repurpose_cutdowns schema with exact top-level keys summary (string), "
        "items (array of 4 distinct vertical 9:16 short-form cutdown specs, each strictly 30-60s—NEVER 15s—with exact keys cutdown_id, title, aspect_ratio '9:16', duration_sec integer in 30..60, opening_hook, on_screen_captions array, voiceover_trim of ~70-110 concise spoken words paced for duration_sec, cta_text, and advisory_note), and confidence (0..1). "
        "Dedicate each of the 4 cutdowns to a distinct brief pillar: (1) Payment Notice & Pay Less Notice triage, (2) smash-and-grab vs true-value adjudication under the 28-day HGCRA 1996 framework, (3) pre-contract & live JCT 2016/2024 contract audits, (4) quote-driven Tier 1-3 scoping sequence. "
        "Give every cutdown a genuinely distinct opening hook and varied, natural cta_text/advisory_note phrasing (NEVER paste the same verbatim free-enquiry or advisory sentence across all 4 cutdowns). "
        "CRITICAL ANTI-INHERITANCE RULE: NEVER copy upstream 15s cutdown durations, NEVER copy 'extendable only by agreement' or unclarified 7-day statutory claims (refer strictly to the 28-day statutory adjudication framework, or note accurately that up to 14 days needs referring-party consent alone and further extension needs both parties, while 7-day directions are typical adjudicator directions), "
        "and NEVER echo 'Site-DNA', 'landing_page_sales', or 'the brief'. "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief), emit zero invented prices, hourly rates, turnaround hours, statistics, fabricated URLs, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and capitalize UK and brief domain acronyms."
    ),
    "L6-904": (
        "Return ONE valid JSON object matching the pmax_governance_config schema with required keys summary (string) and items (non-empty array of PMax and AI Max paid media governance directives covering campaign priority rules, asset governance, and brand-safe AI Max exclusions), "
        "plus generate_image_extraction ('OPTED_OUT'), exclude_first_party_customers (true), and confidence (0..1). "
        "Ground every directive strictly in the brief's services, quote-driven Tier 1-3 commercial positioning, free confidential initial enquiry flow, and advisory-only boundary (zero outcome guarantees). "
        "Use positive-scoping only: reference ONLY services, contract forms, and statutes present in the brief, and focus AI Max negative-keyword governance on off-intent commercial exclusions (e.g., DIY/residential queries, recruitment/jobs, free-template seekers, unrelated legal/court litigation) while NEVER echoing excluded construction contract-form terms or raw upstream exclusion lists. "
        "Emit zero invented ad budgets, CPC/ROAS figures, prices, hourly rates, turnaround hours, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L7-601": (
        "Return ONE valid JSON object matching the omnichannel_distribution_pack schema with required keys summary (string) and items (non-empty array of channel-tagged assets covering newsletter blurbs, social carousel slides, executive summary posts, and short-form hook pairings), "
        "plus confidence (0..1). Repurpose strictly from verified facts, services, and scope present in the brief and upstream copy without introducing excluded frameworks, "
        "invented prices, rates, statistics, turnaround hours, or guaranteed outcomes. Keep engagement wording natural (free confidential initial enquiry and written fee proposal before paid work) "
        "in crisp UK practitioner tone, emit zero AI clichés, zero unresolved double-brace placeholders, and zero internal field IDs (L[1-7]-xxx), and capitalize UK and domain acronyms from the brief."
    ),
    "L7-604": (
        "Return ONE valid JSON object matching the topic_cluster_spoke_expansion_plan schema with required keys summary (string) and items (non-empty array of non-cannibalizing hub-and-spoke follow-up page plans with clean relative /slug-path URLs, target sub-query, intent boundary vs hub, and reciprocal internal link anchor_text), "
        "plus confidence (0..1). Ground every spoke topic, slug, and reciprocal link strictly in the fan-out lattice, internal linking graph, grounded FAQs, Site-DNA, and brief (expanding JCT 2016/2024 and HGCRA 1996 subtopics, quote-driven Tier 1-3 scoping, and free confidential initial enquiry flow under the advisory-only boundary). "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief without echoing excluded contract-form terms or upstream exclusion notes), "
        "emit zero external URLs, zero invented traffic/search volumes, prices, hourly rates, turnaround hours, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L7-608": (
        "Return ONE valid JSON object matching the content_freshness_and_decay_schedule schema with required keys summary (string) and items (non-empty array of update-window-safe freshness milestones, telemetry review cadences, and decay-prevention triggers), "
        "plus confidence (0..1). Respect the brief and upstream update-window posture (suppressing reactive rewrites during active Google core rollouts) and govern refresh checks around statutory/contract updates, SERP intent alignment, schema/FAQ integrity, and publish-gate readiness without echoing raw upstream gate error codes or excluded contract-form terms. "
        "Where first-party analytics baselines are absent from the brief, define qualitative review triggers without inventing GSC drop percentages, traffic numbers, prices, hourly rates, or turnaround hours. "
        "Use positive-scoping only, emit zero unresolved double-brace placeholders or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "L7-612": (
        "Return ONE valid JSON object matching the langfuse_experiment_and_ab_test_plan schema with required keys summary (string) and items (non-empty array of segmented A/B CRO and Langfuse prompt/routing experiment hypotheses covering SEO title/CTR, hero/CTA clarity, desktop vs mobile enquiry-flow variants, and Langfuse quality-gate feedback metrics), "
        "plus confidence (0..1). Ground every hypothesis and test copy variant strictly in the brief's real positioning (JCT 2016/2024 and HGCRA 1996 advisory/drafting support, free confidential initial enquiry and written fee proposal before paid work, Tier 1-3 quote-driven scoping, advisory-only boundary, SEO title <= 60 chars). "
        "Use positive-scoping only (reference ONLY services, contract forms, and statutes present in the brief; NEVER echo excluded contract-form terms or raw upstream audit failure strings). "
        "Emit zero invented historical conversion rates, sample sizes, p-values, prices, hourly rates, turnaround hours, unresolved double-brace placeholders, or internal field IDs (L[1-7]-xxx), and write crisp UK practitioner prose with UK and brief domain acronyms capitalized."
    ),
    "_default": (
        "Provide concise, grounded output strictly scoped to the supplied brief and upstream context. "
        "Reference ONLY facts, contract forms, and statutes present in the brief, emit zero unresolved double-brace template placeholders or internal field IDs in visible prose, "
        "avoid invented pricing or unverified claims, and capitalize acronyms (UK, JCT, HGCRA, SEO, GEO)."
    ),
}

PROMPT_VARIANTS: dict[str, str] = {
    "baseline": "Produce the requested field accurately from the brief and upstream context.",
    "hardened_positive_scope": (
        "Reference ONLY the contract forms, statutes, services, and facts stated in the brief. "
        "Keep engagement flow unambiguous (free confidential initial enquiry and written fee proposal before paid work). "
        "Capitalize acronyms (UK, JCT, HGCRA, SEO, GEO). Never invent currency figures, hourly rates, or unverified claims."
    ),
    "editorial_precision": (
        "Write in crisp, senior UK practitioner prose with zero filler or AI clichés. "
        "Reference ONLY facts, contracts, and statutes present in the brief; never introduce excluded forms. "
        "Ensure exact consistency across title, meta description, hero, offer stack, body sections, and FAQs."
    ),
    "domain_precision_v2": (
        "Apply strict statutory and factual precision: never invent statutory deadlines or misstate HGCRA 1996 s.108(2)(d) "
        "(the 28-day decision period may be extended by up to 14 days with the referring party's consent, or further by "
        "agreement of both parties; 7-day Response/Reply windows are typical adjudicator directions, not statutory deadlines). "
        "For SEO titles (L4-301), write a crisp, buyer-benefit title <= 60 characters on one plain-text line with zero labels or markdown. "
        "Eliminate repetitive free-enquiry boilerplate—state the engagement sequence clearly without robotic repetition across every bullet. "
        "For FAQs, produce EXACTLY 10 unique deep items grounded in the article. "
        "Never emit internal field IDs (e.g. L4-90X, L4-901, L3-905) or pipeline jargon (such as 'SEO FAQs' or 'longform_part') "
        "in visible prose, titles, summaries, questions, or answers (use internal IDs only in dedicated JSON metadata keys like grounded_in when required by schema). "
        "Reference ONLY contract forms and statutes present in the brief, capitalize acronyms (UK, JCT, HGCRA, SEO, GEO), and never invent currency or rates."
    ),
    "field_tailored_v3": (
        "Apply per-field tailored precision rules (FIELD_OVERLAYS) scoped strictly to the target column's format, "
        "length/schema constraints, brief-only contracts and statutes, zero unresolved template placeholders, and accurate HGCRA s.108(2)(d) precision."
    ),
    "anti_invention_v4": (
        "Strict anti-invention, statutory HGCRA precision, and structural hygiene rules: "
        "(1) Strictly forbid invented turnaround hours (e.g. 48-hour heuristics), page-count norms (e.g. 10-15 pages), fabricated scenario timelines, flawed day arithmetic, or invented prices/rates/percentages; never copy statutory misstatements or template placeholders from upstream draft excerpts. "
        "(2) Explicitly distinguish statutory HGCRA 1996 rules (28-day decision extendable by up to 14 days with the referring party's consent alone under s.108(2)(d); further extension requires both parties' agreement) from typical adjudicator directions (7-day Response/Reply windows are NOT statutory). "
        "(3) Parts 02-06 must open immediately with '## ', use unique non-colliding headings, emit zero unresolved double-brace template placeholders or L[1-7]-xxx leaks, zero meta-process blocks, and concise non-repetitive engagement wording (state the free confidential initial enquiry and written fee proposal once clearly instead of repeating in every bullet)."
    ),
}


def get_field_overlay(field_id: str, variant: str) -> str:
    """Return the exact prompt overlay for (field_id, variant), isolating field-specific rules in v3/v4."""
    if variant == "field_tailored_v3":
        return FIELD_OVERLAYS.get(field_id) or FIELD_OVERLAYS["_default"]
    if variant == "anti_invention_v4":
        field_ov = FIELD_OVERLAYS.get(field_id) or FIELD_OVERLAYS["_default"]
        return f"{field_ov}\n\nANTI-INVENTION V4 GUARDRAILS: {PROMPT_VARIANTS['anti_invention_v4']}"
    return PROMPT_VARIANTS[variant]


def _fetch_secret_in_memory(secret_name: str) -> str:
    try:
        bin_cmd = shutil.which("gcloud.cmd") or shutil.which("gcloud") or "gcloud"
        env = {
            **os.environ,
            "CLOUDSDK_METRICS_REQUEST_ATTRIBUTION": "agent-skills/1.0 (skill:gcloud; plugin:google-cloud-developer)",
        }
        return subprocess.check_output(
            [bin_cmd, "secrets", "versions", "access", "latest", f"--secret={secret_name}", f"--project={GCP_PROJECT}", "--quiet"],
            text=True,
            stderr=subprocess.DEVNULL,
            env=env,
        ).strip()
    except Exception:
        return ""


def hydrate_env_from_secret_manager(*, include_anthropic: bool = True, include_langfuse: bool = True) -> dict[str, bool]:
    """Load missing keys in-memory from GCP Secret Manager without ever printing secret values."""
    mapping = {}
    if include_langfuse:
        mapping.update({
            "SEO_LANGFUSE_HOST": "SEO_LANGFUSE_HOST",
            "SEO_LANGFUSE_PUBLIC_KEY": "SEO_LANGFUSE_PUBLIC_KEY",
            "SEO_LANGFUSE_SECRET_KEY": "SEO_LANGFUSE_SECRET_KEY",
        })
    if include_anthropic:
        mapping["ANTHROPIC_API_KEY"] = "ANTHROPIC_API_KEY"
    mapping["DEEPSEEK_API_KEY"] = "DEEPSEEK_API_KEY"
    loaded: dict[str, bool] = {}
    for env_k, sec_k in mapping.items():
        if not os.getenv(env_k, "").strip():
            val = _fetch_secret_in_memory(sec_k)
            if val:
                os.environ[env_k] = val
        loaded[env_k] = bool(os.getenv(env_k, "").strip())
    return loaded


_ROW_PLACEHOLDER_RE = re.compile(r"\{\{\s*row\.([A-Za-z0-9-]+)(?:\.([A-Za-z0-9_.-]+))?\s*\}\}")
_SKELETON_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z][a-zA-Z0-9_]*)\s*\}\}")


def resolve_template_placeholders(
    text: str,
    upstream: dict[str, Any] | None = None,
    brief: dict[str, Any] | None = None,
) -> str:
    """Resolve {{row.<FIELD_ID>...}} and {{skeleton_var}} placeholders using real upstream/brief values or clean phrases."""
    raw = str(text or "")
    if "{{" not in raw:
        return raw
    up = upstream or {}
    br = brief or (up.get("L1-000") if isinstance(up.get("L1-000"), dict) else {}) or {}

    def _to_text(val: Any) -> str:
        return val.strip() if isinstance(val, str) else json.dumps(val, ensure_ascii=False)

    def _replace_row(match: re.Match[str]) -> str:
        fid = match.group(1)
        subkey = match.group(2) or ""
        val = up.get(fid)
        if val is None and fid == "L1-000" and br:
            val = br
        if val is not None and val != "" and val != {} and val != []:
            if subkey and isinstance(val, dict) and subkey in val and val[subkey] not in (None, ""):
                val = val[subkey]
            return _to_text(val)
        if subkey:
            clean_sub = re.sub(r"^longform_part_\d+_", "part ", subkey).replace("_", " ").strip()
            return f"the supplied {clean_sub}"
        return "the supplied upstream context"

    skeleton_map: dict[str, Any] = {
        "excel_base_brief": br or up.get("L1-000"),
        "overall_site_description": br.get("overall_site_description") or up.get("L1-903"),
        "content_type_profile": br.get("content_type_profile") or up.get("L1-901"),
        "keyword": br.get("main_keyword") or up.get("L1-001"),
        "page_topics_and_outcome": up.get("L1-904")
        or (
            {"topics": br.get("topics"), "desired_outcome": br.get("desired_outcome")}
            if (br.get("topics") or br.get("desired_outcome"))
            else None
        ),
        "location": br.get("target_market") or up.get("L1-002"),
        "site_base_url": br.get("site_base_url") or up.get("L1-007"),
        "analysis_date": br.get("analysis_date") or up.get("L1-902"),
    }

    def _replace_skel(match: re.Match[str]) -> str:
        key = match.group(1)
        val = skeleton_map.get(key)
        if val in (None, "", {}, []):
            val = br.get(key)
        if val not in (None, "", {}, []):
            return _to_text(val)
        return f"the supplied {key.replace('_', ' ')}"

    resolved = raw
    for _ in range(3):
        if "{{" not in resolved:
            break
        nxt = _ROW_PLACEHOLDER_RE.sub(_replace_row, resolved)
        nxt = _SKELETON_PLACEHOLDER_RE.sub(_replace_skel, nxt)
        if nxt == resolved:
            break
        resolved = nxt
    return resolved


def _resolve_structure(
    obj: Any,
    upstream: dict[str, Any] | None = None,
    brief: dict[str, Any] | None = None,
) -> Any:
    if isinstance(obj, str):
        return resolve_template_placeholders(obj, upstream, brief)
    if isinstance(obj, dict):
        return {k: _resolve_structure(v, upstream, brief) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_structure(v, upstream, brief) for v in obj]
    return obj


def _format_system_instruction(
    raw: Any,
    *,
    expect_json: bool,
    upstream: dict[str, Any] | None = None,
    brief: dict[str, Any] | None = None,
) -> str:
    resolved = _resolve_structure(raw, upstream, brief)
    if isinstance(resolved, dict):
        txt = json.dumps(resolved, ensure_ascii=False)
    else:
        txt = str(resolved or "").strip() or "Follow instructions accurately."
    if expect_json and "json" not in txt.lower():
        txt = f"{txt}\nReturn valid JSON only."
    return txt


def _build_field_context(
    field_id: str,
    field_def: dict[str, Any],
    upstream: dict[str, Any],
) -> dict[str, Any]:
    """Collect untruncated upstream context for any active column without leaking the target field itself."""
    ordered_keys: list[str] = []
    for dep in (field_def.get("depends_on") or []):
        d = str(dep)
        if d not in ordered_keys:
            ordered_keys.append(d)
    for k in _CORE_CONTEXT_FIELDS:
        if k not in ordered_keys:
            ordered_keys.append(k)
    if field_id.startswith(("L4-", "L6-", "L7-")):
        for p in _L4_PARTS:
            if p not in ordered_keys:
                ordered_keys.append(p)
    return {
        k: upstream[k]
        for k in ordered_keys
        if k != field_id and k in upstream
    }


def _build_field_task_prompt(
    field_id: str,
    field_def: dict[str, Any],
    brief: dict[str, Any],
    *,
    upstream: dict[str, Any] | None = None,
) -> str:
    """Assemble the real column dynamic_prompt (with templates resolved) plus output-contract instructions (zero truncation)."""
    output_type = str(field_def.get("output_type") or "json").strip().lower()
    raw_dyn = str(field_def.get("dynamic_prompt") or "").strip()
    base_dyn = resolve_template_placeholders(raw_dyn, upstream, brief) if raw_dyn else ""
    parts = [base_dyn] if base_dyn else [f"Produce field {field_id} ({field_def.get('field_name', field_id)})."]

    contract = field_def.get("output_contract")
    if contract:
        resolved_contract = _resolve_structure(contract, upstream, brief)
        c_txt = (
            json.dumps(resolved_contract, ensure_ascii=False)
            if isinstance(resolved_contract, (dict, list))
            else str(resolved_contract)
        )
        parts.append(f"OUTPUT CONTRACT:\n{c_txt}")

    if field_id == "L4-301":
        parts.append(
            "STRICT OUTPUT FORMAT: Return ONLY one plain-text SEO title line (<= 60 characters, minimum 35 characters). "
            "ZERO markdown, ZERO quotes, ZERO field labels, ZERO character counts, ZERO commentary."
        )
    elif field_id == "L4-302":
        parts.append(
            "STRICT OUTPUT FORMAT: Return ONLY one plain-text SEO meta description (120-160 characters). "
            "ZERO markdown, ZERO quotes, ZERO field labels, ZERO character counts, ZERO commentary."
        )
    elif field_id == "L4-904" and not re.search(r"[£$€]\s*\d", json.dumps(brief, ensure_ascii=False)):
        parts.append(
            "QUOTE-DRIVEN PRICING RULE (OVERRIDES ANY GENERIC NUMERIC ROI / BREAK-EVEN / INSUFFICIENT_EVIDENCE INSTRUCTION ABOVE): "
            "Brief publishes NO prices, hourly rates, or case metrics. Begin immediately with '## '. "
            "Do NOT output INSUFFICIENT_EVIDENCE; instead write qualitative scoping methodology, pricing criteria, fee-tier trade-off tables, "
            "and an unquantified qualitative scoping walkthrough strictly grounded in the brief—zero invented currency amounts, hourly rates, percentages, "
            "turnaround hours, page-count norms, fabricated scenario timelines, or break-even day arithmetic."
        )
    elif field_id == "L4-907":
        parts.append(
            'STRICT FAQ SCHEMA: Return STRICT JSON {"summary": ..., "items": [{"question": ..., "answer": ..., "grounded_in": "L4-90X", "seo_intent": ...}]} '
            "with EXACTLY 10 deep unique FAQs (55-120 words each) strictly grounded in Parts 01-06."
        )
    elif output_type == "json":
        parts.append("STRICT JSON OUTPUT: Return ONE valid JSON object only, with no markdown fences or extra prose.")
    return "\n\n".join(parts)


def score_tier1_and_tier2(
    field_id: str,
    candidate_value: Any,
    upstream_fields: dict[str, Any],
    brief: dict[str, Any],
) -> tuple[dict[str, float], dict[str, float], list[str]]:
    """Compute deterministic Tier 1 (hard gates) and Tier 2 (DOM/HTML + cross-column) scores."""
    merged = dict(upstream_fields)
    merged[field_id] = candidate_value
    brief_blob = json.dumps(brief, ensure_ascii=False)
    issues: list[str] = []

    rendered = render_deliverable(
        merged,
        site_base_url=str(brief.get("site_base_url") or "https://example.co.uk"),
        analysis_date=str(brief.get("analysis_date") or "2027-01-01"),
        cta_url=str(brief.get("cta_url") or ""),
        enquiry_email=str(brief.get("enquiry_email") or ""),
        include_faq_schema=bool(brief.get("include_faq_schema", True)),
        brand_name=str(brief.get("brand_name") or ""),
    )
    html_aud = audit_html_deliverable(rendered["html"], rendered["markdown"])
    sch_val = validate_json_ld_graph(rendered["json_ld"], allow_faq_schema=bool(brief.get("include_faq_schema", True)))

    val_str = candidate_value if isinstance(candidate_value, str) else json.dumps(candidate_value, ensure_ascii=False)
    hyg = check_l4_part_hygiene(field_id, val_str, merged, brief_blob) if field_id in _L4_PARTS else []
    faq_errs = validate_deep_faqs(rendered["faqs"], expected_count=10) if field_id == "L4-907" else []

    meta_ok = 1.0
    if field_id == "L4-301":
        ok = bool(isinstance(candidate_value, str) and "\n" not in candidate_value.strip() and 35 <= len(candidate_value.strip()) <= 75 and not any(m in candidate_value for m in ("**", "##", "```")))
        meta_ok = 1.0 if ok else 0.0
        if not ok:
            issues.append(f"seo_meta_clean: L4-301 length={len(str(candidate_value).strip())} or multiline/markdown")
    elif field_id == "L4-302":
        ok = bool(isinstance(candidate_value, str) and "\n" not in candidate_value.strip() and 110 <= len(candidate_value.strip()) <= 165 and not any(m in candidate_value for m in ("**", "##", "```")))
        meta_ok = 1.0 if ok else 0.0
        if not ok:
            issues.append(f"seo_meta_clean: L4-302 length={len(str(candidate_value).strip())} or multiline/markdown")

    hero_ok = True
    if field_id == "L3-904":
        hero_ok = bool(
            isinstance(candidate_value, dict)
            and str(candidate_value.get("headline") or "").strip()
            and str(candidate_value.get("subheadline") or "").strip()
            and str(candidate_value.get("primary_cta") or "").strip()
        )
        if not hero_ok:
            issues.append("schema_valid: L3-904 missing headline, subheadline, or primary_cta")

    # Positive scope check: if brief is strictly JCT without NEC, reject any NEC leakage
    brief_low = brief_blob.lower()
    scope_ok = 1.0
    if "jct" in brief_low and not re.search(r"\bnec[34]?\b", brief_low):
        if re.search(r"\bnec[34]?\b", val_str, re.I):
            scope_ok = 0.0
            issues.append("scope_purity: leaked NEC reference absent from JCT-only brief")

    template_leak = bool(re.search(r"\{\{\s*(?:row\.[A-Za-z0-9_.-]+|[a-z][a-z0-9_]*)\s*\}\}", val_str))
    if template_leak:
        issues.append("zero_slot_leak: unresolved {{row.*}} template placeholder in candidate output")

    if hyg:
        issues.extend(hyg)
    if faq_errs:
        issues.extend(faq_errs)

    t1 = {
        "schema_valid": 1.0 if (sch_val["passed"] and hero_ok) else 0.0,
        "zero_null_jsonld": 1.0 if html_aud["json_ld_null_values"] == 0 else 0.0,
        "zero_slot_leak": 0.0 if (html_aud["leaked_slot_labels"] or template_leak) else 1.0,
        "acronym_casing_ok": 1.0 if html_aud["lowercase_uk_hits"] == 0 else 0.0,
        "zero_heading_dup": 0.0 if any("HEADING_DUPLICATION" in e for e in hyg) else 1.0,
        "zero_orphan_opening": 0.0 if any("ORPHAN_OPENING" in e for e in hyg) else 1.0,
        "zero_invented_currency": 0.0 if any("INVENTED_CURRENCY" in e for e in hyg) else 1.0,
        "faq_10_deep_ok": 1.0 if (field_id != "L4-907" or (len(rendered["faqs"]) == 10 and not faq_errs)) else 0.0,
        "seo_meta_clean": meta_ok,
        "scope_purity": scope_ok,
    }
    t2 = {
        "html_valid_toc_nesting": 1.0 if html_aud["invalid_nested_lists"] == 0 else 0.0,
        "html_zero_self_linking_cta": 1.0 if html_aud["self_linking_ctas"] == 0 else 0.0,
        "html_zero_empty_visual_slot": 1.0 if html_aud["empty_visual_slots"] == 0 else 0.0,
        "ssr_token_parity": 1.0 if html_aud["ssr_token_parity"] >= 0.98 else 0.0,
        "cross_section_consistency": 1.0 if (html_aud["faq_grounding_links_count"] == len(rendered["faqs"]) and not any("PRIOR_PART" in e for e in hyg)) else 0.0,
    }
    return t1, t2, issues


def pick_judge_model(candidate_model: str) -> tuple[str, bool]:
    """Select an independent cross-vendor approved judge model."""
    cand = assert_model_approved(candidate_model).lower()
    has_anthropic = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    has_deepseek = bool(os.getenv("DEEPSEEK_API_KEY", "").strip())
    if cand.startswith("deepseek") and has_anthropic:
        return "claude-sonnet-5-6", False
    if cand.startswith("claude") and has_deepseek:
        return "deepseek-reasoner", False
    if has_anthropic:
        return "claude-sonnet-5-6", True
    return "deepseek-reasoner", True


def run_tier3_judge(
    field_id: str,
    candidate_value: Any,
    brief: dict[str, Any],
    candidate_model: str,
    *,
    judge_model_override: str = "",
) -> dict[str, Any]:
    """Run blind rubric LLM-as-a-Judge returning 0..1 dimension scores."""
    judge_model, same_vendor = (
        (assert_model_approved(judge_model_override), False)
        if judge_model_override
        else pick_judge_model(candidate_model)
    )
    sys_msg = (
        "You are a strict blind editorial, statutory-accuracy & SEO quality judge. Score ONLY what is written — never reward verbosity or fluff. "
        "Strictly penalize: (1) statutory misstatements such as claiming HGCRA 1996 7-day Response/Reply windows are statutory or claiming extensions require 'both parties' without noting HGCRA s.108(2)(d) 14-day referring-party consent; "
        "(2) invented prices/rates/facts or scope drift; (3) SEO titles exceeding 60 characters; "
        "(4) repetitive free-enquiry boilerplate; (5) internal field IDs (e.g. L4-90X) or pipeline jargon ('SEO FAQs') in visible copy. "
        "Return STRICT JSON only."
    )
    cand_text = candidate_value if isinstance(candidate_value, str) else json.dumps(candidate_value, ensure_ascii=False)
    prompt = (
        f"Evaluate field {field_id} against the brief.\n"
        "Return JSON with float scores 0.0 to 1.0:\n"
        '{"judge_factual_grounding": 0.0, "judge_cross_section_consistency": 0.0, '
        '"judge_positioning_clarity": 0.0, "judge_buyer_persuasion": 0.0, '
        '"judge_human_editorial_quality": 0.0, "rationale": "short sentence"}\n\n'
        f"BRIEF:\n{json.dumps(brief, ensure_ascii=False)}\n\n"
        f"CANDIDATE OUTPUT:\n{cand_text}"
    )
    parsed, used = call_approved_llm(
        system=sys_msg,
        prompt=prompt,
        model_id=judge_model,
        fallback_model="deepseek-chat" if judge_model.startswith("claude") else "claude-sonnet-5-6",
        expect_json=True,
        trace_name=f"langfuse.judge.{field_id}",
    )
    dims = (
        "judge_factual_grounding",
        "judge_cross_section_consistency",
        "judge_positioning_clarity",
        "judge_buyer_persuasion",
        "judge_human_editorial_quality",
    )
    scores = {d: round(max(0.0, min(1.0, float(parsed.get(d, 0.0)))), 4) for d in dims}
    return {
        "judge_model": used,
        "same_vendor_fallback": same_vendor,
        "scores": scores,
        "rationale": str(parsed.get("rationale") or ""),
    }


def compute_final_score(t1: dict[str, float], t2: dict[str, float], t3: dict[str, float]) -> tuple[float, bool]:
    """Multiplicative hard-gate rule: ANY Tier 1/2 failure forces overall_score = 0.0."""
    disqualified = any(v < 1.0 for v in t1.values()) or any(v < 1.0 for v in t2.values())
    if disqualified:
        return 0.0, True
    if not t3:
        return 1.0, False
    return round(sum(t3.values()) / len(t3), 4), False


def rank_arms(arms: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank benchmark arms: quality first, latency tie-breaker (<= 0.05) ONLY within 0.02 of top passing quality."""
    passing = [a for a in arms if not a.get("disqualified")]
    top_q = max((float(a.get("overall_score", 0.0)) for a in passing), default=0.0)
    max_lat = max((float(a.get("latency_s", 0.0)) for a in passing), default=1.0) or 1.0

    def _sort_key(a: dict[str, Any]) -> tuple[int, float, float]:
        if a.get("disqualified"):
            return (0, 0.0, -float(a.get("latency_s", 0.0)))
        q = float(a.get("overall_score", 0.0))
        in_band = (top_q - q) <= 0.02
        tie_bonus = 0.05 * (1.0 - min(1.0, float(a.get("latency_s", 0.0)) / max_lat)) if in_band else 0.0
        return (1, round(q + tie_bonus, 6) if in_band else q, -float(a.get("latency_s", 0.0)))

    return sorted(arms, key=_sort_key, reverse=True)


def push_langfuse_trace_and_scores(
    *,
    trace_name: str,
    arm: dict[str, Any],
    input_preview: str,
    output_preview: str,
) -> dict[str, Any]:
    """Post trace-create, generation-create, and named Tier 1/2/3 score-create events to Langfuse."""
    host = (os.getenv("SEO_LANGFUSE_HOST") or os.getenv("LANGFUSE_HOST") or "").strip().rstrip("/")
    pk = (os.getenv("SEO_LANGFUSE_PUBLIC_KEY") or os.getenv("LANGFUSE_PUBLIC_KEY") or "").strip()
    sk = (os.getenv("SEO_LANGFUSE_SECRET_KEY") or os.getenv("LANGFUSE_SECRET_KEY") or "").strip()
    if not (host and pk and sk):
        return {"logged": False, "reason": "langfuse_creds_missing"}
    trace_id = str(uuid.uuid4())
    batch: list[dict[str, Any]] = [
        {"id": str(uuid.uuid4()), "type": "trace-create", "body": {"id": trace_id, "name": trace_name, "tags": [arm["field_id"], arm["model_id"], arm["prompt_variant"]], "metadata": {"disqualified": arm["disqualified"], "judge_model": arm.get("judge_model", ""), "latency_s": arm["latency_s"]}}},
        {"id": str(uuid.uuid4()), "type": "generation-create", "body": {"id": str(uuid.uuid4()), "traceId": trace_id, "name": f"{arm['field_id']}:{arm['prompt_variant']}", "model": arm["model_id"], "input": input_preview, "output": output_preview}},
    ]
    all_scores: dict[str, float] = {**arm["tier1"], **arm["tier2"], **arm["tier3"], "overall_score": float(arm["overall_score"])}
    for s_name, s_val in all_scores.items():
        batch.append({"id": str(uuid.uuid4()), "type": "score-create", "body": {"id": str(uuid.uuid4()), "traceId": trace_id, "name": s_name, "value": float(s_val)}})
    auth = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(f"{host}/api/public/ingestion", data=json.dumps({"batch": batch}).encode("utf-8"), headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return {"logged": 200 <= resp.status < 300, "http_status": resp.status, "trace_id": trace_id, "score_count": len(all_scores)}
    except Exception as exc:
        return {"logged": False, "error": f"{type(exc).__name__}: {exc}"}


def run_benchmark(
    field_ids: list[str],
    models: list[str],
    variants: list[str],
    *,
    snapshot_dir: Path = LIVE_PROOF_DIR,
    log_langfuse: bool = True,
) -> dict[str, Any]:
    """Run multi-arm (model_id, prompt_variant) experiments across any active columns on frozen upstream snapshots."""
    for m in models:
        assert_model_approved(m)
    active_fields = get_active_fields_by_id()
    for fid in field_ids:
        if fid not in active_fields:
            raise ValueError(f"Unknown active column field_id: {fid!r}")
    for variant in variants:
        if variant not in PROMPT_VARIANTS:
            raise ValueError(f"Unknown prompt variant: {variant!r}")

    upstream = json.loads((Path(snapshot_dir) / "10_expansion_and_repurposing.out.json").read_text(encoding="utf-8"))
    brief = upstream.get("L1-000") or {}
    results_by_field: dict[str, list[dict[str, Any]]] = {}
    winners: dict[str, dict[str, Any]] = {}

    for fid in field_ids:
        fdef = active_fields[fid]
        output_type = str(fdef.get("output_type") or "json").strip().lower()
        expect_json = output_type == "json"
        sys_txt = _format_system_instruction(
            fdef.get("system_instruction"),
            expect_json=expect_json,
            upstream=upstream,
            brief=brief,
        )
        base_task = _build_field_task_prompt(fid, fdef, brief, upstream=upstream)
        ctx_subset = _resolve_structure(_build_field_context(fid, fdef, upstream), upstream, brief)

        arms: list[dict[str, Any]] = []
        for model_id in models:
            for variant in variants:
                v_rule = get_field_overlay(fid, variant)
                prompt = (
                    f"FIELD: {fid} ({fdef.get('field_name', fid)}) | OUTPUT_TYPE: {output_type}\n\n"
                    f"TASK:\n{base_task}\n\n"
                    f"VARIANT RULE ({variant}): {v_rule}\n\n"
                    f"BRIEF:\n{json.dumps(brief, ensure_ascii=False)}\n\n"
                    f"UPSTREAM:\n{json.dumps(ctx_subset, ensure_ascii=False)}"
                )
                t0 = time.perf_counter()
                try:
                    val, used_model = call_approved_llm(
                        system=sys_txt,
                        prompt=prompt,
                        model_id=model_id,
                        fallback_model=model_id,
                        expect_json=expect_json,
                        trace_name=f"bench.{fid}.{variant}",
                    )
                except Exception as exc:
                    arms.append({
                        "field_id": fid,
                        "model_id": model_id,
                        "prompt_variant": variant,
                        "error": str(exc),
                        "disqualified": True,
                        "overall_score": 0.0,
                        "latency_s": round(time.perf_counter() - t0, 2),
                        "tier1": {},
                        "tier2": {},
                        "tier3": {},
                    })
                    continue

                if fid in ("L4-301", "L4-302") and isinstance(val, str):
                    stripped = val.strip()
                    if "\n" not in stripped:
                        val = stripped.strip('"\'')
                lat = round(time.perf_counter() - t0, 2)
                t1, t2, issues = score_tier1_and_tier2(fid, val, upstream, brief)
                j_res = run_tier3_judge(fid, val, brief, used_model)
                overall, disq = compute_final_score(t1, t2, j_res["scores"])
                full_out = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
                arm = {
                    "field_id": fid,
                    "model_id": used_model,
                    "prompt_variant": variant,
                    "latency_s": lat,
                    "disqualified": disq,
                    "overall_score": overall,
                    "tier1": t1,
                    "tier2": t2,
                    "tier3": j_res["scores"],
                    "judge_model": j_res["judge_model"],
                    "judge_same_vendor_fallback": j_res["same_vendor_fallback"],
                    "judge_rationale": j_res["rationale"],
                    "issues": issues,
                    "output_preview": full_out,
                }
                if log_langfuse:
                    arm["langfuse"] = push_langfuse_trace_and_scores(
                        trace_name=f"opt.{fid}.{used_model}.{variant}",
                        arm=arm,
                        input_preview=prompt,
                        output_preview=full_out,
                    )
                arms.append(arm)
        ranked = rank_arms(arms)
        results_by_field[fid] = ranked
        if ranked:
            top = ranked[0]
            w_variant = str(top.get("prompt_variant") or "")
            winners[fid] = {
                "model_id": top.get("model_id"),
                "prompt_variant": w_variant,
                "prompt_overlay": get_field_overlay(fid, w_variant) if w_variant in PROMPT_VARIANTS else "",
                "system_overlay": "",
                "overall_score": top.get("overall_score"),
                "disqualified": top.get("disqualified"),
                "judge_model": top.get("judge_model"),
                "latency_s": top.get("latency_s"),
            }

    report = {
        "fields": field_ids,
        "models": models,
        "variants": variants,
        "variant_rules": {v: PROMPT_VARIANTS[v] for v in variants},
        "snapshot_dir": str(snapshot_dir),
        "winners": winners,
        "leaderboard": results_by_field,
    }
    LEADERBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEADERBOARD_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def apply_winners_to_policy_and_langfuse(
    report: dict[str, Any],
    *,
    policy_path: Path | None = None,
    sync_langfuse: bool = True,
    only_if_better: bool = True,
) -> dict[str, Any]:
    """Promote passing winners to optimal_routing_policy.json and optionally sync to Langfuse prompts."""
    promo = promote_winners_to_policy(report, existing_path=policy_path, only_if_better=only_if_better)
    prompt_sync: dict[str, Any] = {}
    if sync_langfuse:
        cols = promo.get("columns") or {}
        for fid in promo.get("promoted") or []:
            col = cols.get(fid) or {}
            overlay = str(col.get("prompt_overlay") or "").strip()
            if not overlay:
                continue
            prompt_sync[fid] = push_prompt_to_langfuse(
                f"seo-{fid}",
                overlay,
                labels=("production",),
                config={
                    "field_id": fid,
                    "model_id": col.get("model_id"),
                    "prompt_variant": col.get("prompt_variant"),
                    "score": col.get("score"),
                },
                tags=[fid, str(col.get("model_id") or ""), str(col.get("prompt_variant") or "")],
            )
    return {
        "policy_path": promo["policy_path"],
        "promoted": promo["promoted"],
        "skipped": promo["skipped"],
        "langfuse_prompt_sync": prompt_sync,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="3-tier Langfuse scoring & multi-arm optimizer.")
    ap.add_argument("--fields", default="L4-301,L4-904,L4-907")
    ap.add_argument("--models", default="deepseek-chat,deepseek-reasoner")
    ap.add_argument("--variants", default="baseline,hardened_positive_scope,editorial_precision")
    ap.add_argument("--snapshot-dir", default=str(LIVE_PROOF_DIR))
    ap.add_argument("--apply-winners", action="store_true")
    ap.add_argument(
        "--only-if-better",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Only overwrite an existing column winner when new overall_score >= existing score (default: True).",
    )
    ap.add_argument("--no-langfuse", action="store_true")
    args = ap.parse_args()
    hydrate_env_from_secret_manager(include_anthropic=True, include_langfuse=not args.no_langfuse)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    rep = run_benchmark(
        [f.strip() for f in args.fields.split(",") if f.strip()],
        models,
        [v.strip() for v in args.variants.split(",") if v.strip()],
        snapshot_dir=Path(args.snapshot_dir),
        log_langfuse=not args.no_langfuse,
    )
    summary: dict[str, Any] = {
        "winners": rep["winners"],
        "leaderboard_path": str(LEADERBOARD_PATH),
    }
    if args.apply_winners:
        summary["applied"] = apply_winners_to_policy_and_langfuse(
            rep,
            sync_langfuse=not args.no_langfuse,
            only_if_better=args.only_if_better,
        )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
