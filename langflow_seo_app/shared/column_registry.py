"""Load the 236-column registry and map active (60) + extended (236) columns into 10 domain flows."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
FIELD_LIBRARY_PATH = (
    REPO_ROOT
    / "waterfall-content-os"
    / "waterfall-content-os"
    / "data"
    / "imports"
    / "enterprise_v2"
    / "field_library_v2.json"
)

FLOW_SPECS: tuple[dict[str, Any], ...] = (
    {
        "flow_id": "01_preparation_intake_and_dna",
        "title": "01 — Preparation, Intake & Site DNA",
        "description": "Left-to-right brief intake, webpage kind normalization, Google update window, Site-DNA adapter, and audience persona (10 active columns).",
        "field_ids": ("L1-000", "L1-903", "L1-901", "L1-001", "L1-904", "L1-002", "L1-007", "L1-902", "L1-905", "L1-005"),
        "extended_levels": (1,),
        "upstream": (),
    },
    {
        "flow_id": "02_research_and_strategy",
        "title": "02 — Research & Strategy",
        "description": "Search intent, competitor/entity gap map, GenAI surface metrics, query fan-out lattice, Discover check, and CRO baseline (6 active columns).",
        "field_ids": ("L2-101", "L2-102", "L2-901", "L2-902", "L2-903", "L2-904"),
        "extended_levels": (2,),
        "upstream": ("01_preparation_intake_and_dna",),
    },
    {
        "flow_id": "03_planning_outline_hero_offer",
        "title": "03 — Planning, Outline, Hero & Offer Stack",
        "description": "Multi-part outline, draft plan, internal links graph, 3-second confidence hero, and Conversion Offer Stack (5 active columns).",
        "field_ids": ("L3-901", "L3-902", "L3-903", "L3-904", "L3-905"),
        "extended_levels": (3,),
        "upstream": ("02_research_and_strategy",),
    },
    {
        "flow_id": "04_text_longform_writing",
        "title": "04 — Text & Long-Form Writing",
        "description": "SEO meta title/description/slug, Parts 01-06 prose, objection-snapping CTA microcopy, and rhythm check (11 active columns).",
        "field_ids": ("L4-301", "L4-302", "L4-303", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-908", "L4-909"),
        "extended_levels": (4,),
        "upstream": ("03_planning_outline_hero_offer",),
    },
    {
        "flow_id": "05_faq_deep_seo",
        "title": "05 — Deep SEO FAQ (10 Questions)",
        "description": "Dedicated 4-node flow: section extractor -> 10-question SEO miner -> deep FAQ author -> deterministic anchor grounder (L4-907).",
        "field_ids": ("L4-907",),
        "extended_levels": (),
        "upstream": ("04_text_longform_writing",),
    },
    {
        "flow_id": "06_schema_and_commerce",
        "title": "06 — JSON-LD Schema & Commerce Feed",
        "description": "Clean zero-null JSON-LD @graph (with FAQPage toggle) and agentic commerce feed attributes (L4-910, L4-911).",
        "field_ids": ("L4-910", "L4-911"),
        "extended_levels": (),
        "upstream": ("05_faq_deep_seo",),
    },
    {
        "flow_id": "07_media_and_images",
        "title": "07 — Media & Images",
        "description": "Visual brand art direction, hero image prompt, editorial illustrations, infographics, gallery, and social thumbnails (6 active columns).",
        "field_ids": ("L5-901", "L5-902", "L5-903", "L5-904", "L5-905", "L5-906"),
        "extended_levels": (),
        "upstream": ("06_schema_and_commerce",),
    },
    {
        "flow_id": "08_video_script_and_voice",
        "title": "08 — Video Script & Voice",
        "description": "Video brief, scene storyboard, AI video prompts, SSML voiceover script, voice casting, audio/music spec, SRT captions, and 9:16 cutdowns (8 active columns).",
        "field_ids": ("L5-907", "L5-908", "L5-909", "L5-910", "L5-911", "L5-912", "L5-913", "L5-914"),
        "extended_levels": (5,),
        "upstream": ("06_schema_and_commerce",),
    },
    {
        "flow_id": "09_audit_render_and_publish_gate",
        "title": "09 — Audit, Clean HTML5 Render & Publish Gate",
        "description": "Cross-section editorial audit (L6-501), queue/SSR/CWV/pixel/PMax checks, L6-502 gate, clean HTML5 renderer, deterministic HTML/schema audit, and 63-col Excel export.",
        "field_ids": ("L6-501", "L6-515", "L6-901", "L6-902", "L6-903", "L6-904", "L6-502"),
        "extended_levels": (6,),
        "upstream": ("07_media_and_images", "08_video_script_and_voice"),
    },
    {
        "flow_id": "10_expansion_and_repurposing",
        "title": "10 — Expansion & Repurposing",
        "description": "Omnichannel distribution pack, topic cluster spoke plan, freshness/decay schedule, and Langfuse experiment plan (4 active columns).",
        "field_ids": ("L7-601", "L7-604", "L7-608", "L7-612"),
        "extended_levels": (7,),
        "upstream": ("09_audit_render_and_publish_gate",),
    },
)

ACTIVE_FIELD_ORDER: tuple[str, ...] = tuple(fid for sp in FLOW_SPECS for fid in sp["field_ids"])

_WEBPAGE_ARCHETYPES: dict[str, str] = {
    "landing_page_sales": "landing_page_sales",
    "main_service_page": "main_service_page",
    "informational_blog": "informational_blog",
    "technical_deep_dive": "technical_deep_dive",
    "main_service_pricing_page": "main_service_page",
    "saas_pricing_comparison_landing_page": "landing_page_sales",
    "informational_technical_guide_blog": "informational_blog",
    "api_architecture_technical_deep_dive": "technical_deep_dive",
    "homepage": "main_service_page",
    "pricing_page": "landing_page_sales",
    "about_page": "main_service_page",
    "product_page": "landing_page_sales",
    "comparison_page": "landing_page_sales",
    "case_study": "informational_blog",
    "location_page": "main_service_page",
    "category_page": "landing_page_sales",
    "faq_hub": "informational_blog",
    "contact_page": "main_service_page",
    "event_page": "landing_page_sales",
    "portfolio_page": "landing_page_sales",
    "course_page": "landing_page_sales",
    "glossary_page": "informational_blog",
    "whitepaper_page": "technical_deep_dive",
    "changelog_page": "technical_deep_dive",
}


def load_field_library(path: Path | None = None) -> list[dict[str, Any]]:
    """Load all 236 column definitions from field_library_v2.json."""
    src = path or FIELD_LIBRARY_PATH
    raw = json.loads(src.read_text(encoding="utf-8"))
    fields = raw.get("fields", raw) if isinstance(raw, dict) else raw
    if not isinstance(fields, list):
        raise ValueError(f"Expected list of fields in {src}")
    return fields


def get_active_fields_by_id(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return active 60 columns keyed by field_id."""
    return {str(f["field_id"]): f for f in load_field_library(path) if f.get("is_active", True)}


def _classify_extended_flow(field: dict[str, Any]) -> str:
    fid = str(field.get("field_id") or "")
    for sp in FLOW_SPECS:
        if fid in sp["field_ids"]:
            return str(sp["flow_id"])
    name_l = str(field.get("field_name") or "").lower()
    lvl = int(field.get("waterfall_level") or 1)
    if lvl == 1:
        return "01_preparation_intake_and_dna"
    if lvl == 2:
        return "02_research_and_strategy"
    if lvl == 3:
        return "03_planning_outline_hero_offer"
    if lvl == 4:
        if any(k in name_l for k in ("faq", "question", "paa")):
            return "05_faq_deep_seo"
        if any(k in name_l for k in ("schema", "json_ld", "commerce", "merchant", "offer_catalog")):
            return "06_schema_and_commerce"
        return "04_text_longform_writing"
    if lvl == 5:
        if any(k in name_l for k in ("video", "voice", "audio", "ssml", "caption", "srt", "music", "cutdown")):
            return "08_video_script_and_voice"
        return "07_media_and_images"
    if lvl == 6:
        return "09_audit_render_and_publish_gate"
    return "10_expansion_and_repurposing"


def get_extended_catalog_by_flow(path: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """Map ALL 236 columns (active + retired/extended) into the 10 domain flows."""
    grouped: dict[str, list[dict[str, Any]]] = {str(sp["flow_id"]): [] for sp in FLOW_SPECS}
    for f in load_field_library(path):
        target = _classify_extended_flow(f)
        grouped[target].append(
            {
                "field_id": str(f["field_id"]),
                "field_name": str(f.get("field_name") or ""),
                "section": str(f.get("section") or ""),
                "waterfall_level": int(f.get("waterfall_level") or 0),
                "field_mode": str(f.get("field_mode") or ""),
                "is_active": bool(f.get("is_active", True)),
            }
        )
    return grouped


def resolve_webpage_kind(raw_kind: str) -> dict[str, str]:
    """Resolve any webpage kind (canonical, common, hybrid, or custom freeform)."""
    cleaned = re.sub(r"\s+", " ", str(raw_kind or "")).strip() or "main_service_page"
    norm = re.sub(r"[^a-z0-9]+", "_", cleaned.lower()).strip("_")
    canonical = _WEBPAGE_ARCHETYPES.get(norm, "")
    if not canonical:
        if "main_service" in norm or "service_pricing" in norm:
            canonical = "main_service_page"
        elif any(k in norm for k in ("informational", "blog", "glossary", "faq")) and "deep_dive" not in norm:
            canonical = "informational_blog"
        elif any(k in norm for k in ("pricing", "product", "sales", "landing", "comparison", "course", "event")):
            canonical = "landing_page_sales"
        elif any(k in norm for k in ("technical", "whitepaper", "api", "changelog", "spec")):
            canonical = "technical_deep_dive"
        elif any(k in norm for k in ("guide", "case_study", "article")):
            canonical = "informational_blog"
        else:
            canonical = "main_service_page"
    return {
        "webpage_kind": cleaned,
        "canonical_archetype": canonical,
        "adaptation_rules": (
            f"Tailor structure, proof depth, headings, and CTA specifically for '{cleaned}' "
            f"(base archetype: {canonical})."
        ),
    }
