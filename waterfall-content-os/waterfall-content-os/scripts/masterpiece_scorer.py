#!/usr/bin/env python3
"""
Masterpiece Marketing & Explanation Scorer for Enterprise Waterfall v3.0 (60-column spine).

Programmatic 6-dimension evaluator (0-100 composite score + per-dimension breakdown)
plus Site-DNA alignment, Fish Audio TTS prosody/casting verification, and honest
pre-publish deterministic L6 publish-readiness diagnostics:
  1. hook_and_clarity_score         (0.18): 3-second confidence clarity, concrete promise, zero throat-clearing fluff.
  2. explanation_depth_score        (0.20): concrete numbers/units/examples/trade-offs/analogies per 500 words.
  3. persuasion_and_cro_score       (0.17): objection-snapping microcopy, risk reversal, CTA specificity, benefit-before-feature.
  4. human_rhythm_score             (0.18): sentence-length variance (std_dev >= 4), anti-chunking (<= 0.20), zero AI-slop, active voice.
  5. faq_grounding_score            (0.13): L4-907 FAQs directly reference concepts/entities from Parts 01-06 (L4-901..L4-906).
  6. media_and_voice_cohesion_score (0.14): L5-901..L5-914 media/voice aligns with body copy, >= 500x500 floor, negative prompts, SSML/Fish Audio TTS prosody.

Zero external dependencies (Python standard library only).
Exposes `score_pipeline_output(result_dict) -> dict` and CLI `--input-json <path>`.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCORER_VERSION = "3.2.0"

V3_SEO_META_IDS: tuple[str, ...] = ("L4-301", "L4-302", "L4-303")
V3_PROSE_PART_IDS: tuple[str, ...] = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
V3_L4_EXTENDED_IDS: tuple[str, ...] = ("L4-907", "L4-908", "L4-909", "L4-910", "L4-911")
V3_L5_MEDIA_IDS: tuple[str, ...] = tuple(f"L5-{n}" for n in range(901, 915))
V3_EDITORIAL_MEDIA_IDS: tuple[str, ...] = tuple(fid for fid in V3_L5_MEDIA_IDS if fid != "L5-905")
V3_L6_DETERMINISTIC_IDS: tuple[str, ...] = ("L6-901", "L6-902", "L6-903", "L6-502", "L6-515")
V3_L6_AUDIT_IDS: tuple[str, ...] = ("L6-501", "L6-502", "L6-515", "L6-901", "L6-902", "L6-903", "L6-904")
COMMERCIAL_CONTENT_TYPES: frozenset[str] = frozenset({"landing_page_sales", "main_service_page"})
EDITORIAL_TECHNICAL_CONTENT_TYPES: frozenset[str] = frozenset({"informational_blog", "technical_deep_dive"})

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FISH_AUDIO_INLINE_TAG_RE = re.compile(
    r"\((?:calm|confident|empathetic|serious|warm|curious|urgent|authoritative|soft tone|emphatic|pause|short pause|long pause|whisper|excited|matter-of-fact)\)",
    re.IGNORECASE,
)
FISH_AUDIO_PROFILE_TOKENS: tuple[str, ...] = (
    "fish_audio",
    "fish-audio",
    "s2.1-pro",
    "drama-3",
    "tts_tier",
    "reference_id",
    "qwen-audio-3.0-tts-plus",
    "qwen3-tts-flash",
)
LEGACY_PAID_TTS_RE = re.compile(r"\beleven" + r"\s*labs\b", re.IGNORECASE)
LEGACY_L5_4XX_RE = re.compile(r"\bL5-4(?:0[1-9]|[12]\d|3[0-2])\b")
HONEST_CWV_PRE_PUBLISH_STATUSES: frozenset[str] = frozenset(
    {"PRE_PUBLISH_NO_FIELD_RUM", "PRE_PUBLISH_ESTIMATE", "AWAITING_FIELD_RUM"}
)
HONEST_PIXEL_PRE_PUBLISH_STATUSES: frozenset[str] = frozenset(
    {"PRE_PUBLISH_AWAITING_STORE_EVENTS", "AWAITING_STORE_EVENTS"}
)

SITE_DNA_BOILERPLATE_WORDS: frozenset[str] = frozenset(
    {
        "authoritative", "digital", "property", "publishing", "content", "audiences",
        "audience", "dynamic", "subject", "domain", "inferred", "description", "site",
        "producing", "targeting", "convert", "high", "intent", "visitors", "visitor",
        "landing", "page", "sales", "main", "service", "informational", "blog",
        "technical", "deep", "dive", "write", "practitioner", "verified", "context",
        "clear", "benchmarks", "strict", "factual", "grounding", "zero", "cliches",
        "clichés", "cohesive", "editorial", "commercial", "visual", "language",
        "tailored", "contrast", "consistent", "palette", "garbled", "text", "overlays",
        "global", "topics", "topic", "toward", "desired", "outcome", "matching",
        "exact", "model", "depth", "buyer", "sophistication", "credible", "authentic",
        "aligned", "ground", "statistic", "claim", "timeline", "example", "never",
        "assume", "unrelated", "industry", "emit", "retired", "faqpage", "howto",
        "organic", "schema", "spam", "wcag", "profile", "brief", "notes", "source",
        "intake", "mode", "independent", "expand", "specialists",
    }
)

UNRESOLVED_SLOT_RE = re.compile(r"\{\{\s*[^}]+\s*\}\}|\[[a-zA-Z0-9_.\-]+:pending\]")
RETIRED_SCHEMA_RE = re.compile(r'"@type"\s*:\s*"(?:FAQPage|HowTo)"', re.IGNORECASE)

DIMENSION_WEIGHTS: dict[str, float] = {
    "hook_and_clarity_score": 0.18,
    "explanation_depth_score": 0.20,
    "persuasion_and_cro_score": 0.17,
    "human_rhythm_score": 0.18,
    "faq_grounding_score": 0.13,
    "media_and_voice_cohesion_score": 0.14,
}

THROAT_CLEARING_PHRASES: tuple[str, ...] = (
    "in today's world",
    "in today's fast-paced",
    "have you ever wondered",
    "since the dawn of",
    "when it comes to",
    "in this comprehensive guide",
    "it is important to note",
    "in recent years",
    "without further ado",
    "as we all know",
    "needless to say",
    "at the end of the day",
    "there is no denying",
    "in an ever-evolving",
)

CORE_AI_SLOP_PHRASES: tuple[str, ...] = (
    "delve into",
    "in today's fast-paced digital landscape",
    "game-changer",
    "unlock the power of",
    "tapestry",
    "nestled",
)

EXTENDED_AI_SLOP_PHRASES: tuple[str, ...] = (
    "testament to",
    "embark on a journey",
    "revolutionize the way",
    "in the realm of",
    "ever-changing landscape",
    "seamlessly integrate",
    "elevate your",
    "cutting-edge solution",
    "holistic approach",
    "myriad of",
    "plethora of",
    "leverage the power",
    "spearhead",
    "unleash the full potential",
)

GENERIC_FILLER_MARKERS: tuple[str, ...] = (
    "lorem ipsum",
    "placeholder",
    "tbd",
    "todo",
    "grounded specification #",
    "faq_human_ux_section item",
    ":pending]",
)

STOPWORDS: frozenset[str] = frozenset(
    {
        "about", "above", "across", "after", "against", "along", "also", "among",
        "and", "another", "any", "are", "around", "because", "been", "before",
        "being", "below", "between", "both", "but", "can", "could", "does",
        "each", "either", "every", "for", "from", "have", "having", "here",
        "how", "into", "its", "just", "like", "many", "more", "most", "much",
        "must", "need", "not", "now", "often", "one", "only", "other", "our",
        "out", "over", "own", "per", "rather", "same", "should", "since",
        "some", "such", "than", "that", "the", "their", "them", "then", "there",
        "these", "they", "this", "those", "through", "under", "until", "upon",
        "use", "used", "using", "very", "what", "when", "where", "which",
        "while", "who", "why", "will", "with", "within", "without", "work",
        "would", "you", "your",
    }
)

HTML_TAG_RE = re.compile(r"<[^>]+>")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
WORD_RE = re.compile(r"\b[a-zA-Z0-9][a-zA-Z0-9'’\-]*\b")
CONCRETE_NUMBER_UNIT_RE = re.compile(
    r"(?:[\$€£]\s?\d[\d,]*(?:\.\d+)?(?:\s*[kmb])?"
    r"|\b(?:sub-)?\d+(?:\.\d+)?[kmb]?[\s-]*(?:%|ms|us|µs|s|sec|seconds?|min|minutes?|hrs?|hours?|days?|weeks?|months?|years?|yr|px|lufs|wpm|sq\s*ft|sqft|kw|btu|psi|mm|cm|in|ft|x|requests?|req/s|rps|qps|tps|gb|mb|kb|tb|gbps|mbps|million|billion|thousand|microservices?|tenants?|nodes?|users?|seats?|endpoints?)\b"
    r"|\bp(?:50|75|90|95|99(?:\.9)?)\b"
    r"|\b(?:HTTP\s*)?[45]\d\d\b"
    r"|\b(?:SOC\s*2|ISO\s*27001|HIPAA|PCI[\s-]*DSS|WCAG\s*2\.\d)\b"
    r"|\b\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?\b)",
    re.IGNORECASE,
)
MARKDOWN_TABLE_ROW_RE = re.compile(r"^\s*\|.+\|\s*$", re.MULTILINE)
FENCED_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")
LEADING_META_LINE_RE = re.compile(
    r"^(?:\*\*Meta\s+(?:title|description):\*\*.*|---\s*)$",
    re.IGNORECASE | re.MULTILINE,
)

STRUCTURED_CONTAINER_KEYS: tuple[str, ...] = (
    "items",
    "blocks",
    "microcopy_blocks",
    "microcopy",
    "objections",
    "cta_microcopy",
    "placements",
    "entries",
    "tiers",
    "elements",
    "faqs",
    "questions",
    "links",
    "value_anchors",
    "cta_ladder",
    "cards",
    "pairs",
    "sections",
)
STRUCTURED_META_KEYS: frozenset[str] = frozenset(
    {"summary", "confidence", "status", "notes", "meta", "schema_version", "field_id", "version"}
)
PASSIVE_VOICE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being)\s+(?:being\s+)?(?:"
    r"[a-z]+ed|built|made|done|seen|shown|given|taken|known|found|kept|held|sent|written|chosen|broken|driven|sold|told"
    r")\b",
    re.IGNORECASE,
)
DIM_RE = re.compile(r"\b(\d{3,5})\s*[xX×]\s*(\d{3,5})\b")


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _flatten_text_values(value: Any) -> str:
    """Recursively extract only human-readable string values (skipping JSON key names)."""
    parts: list[str] = []

    def _walk(node: Any) -> None:
        if isinstance(node, str):
            s = node.strip()
            if s:
                parts.append(s)
        elif isinstance(node, dict):
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(value)
    return " ".join(parts)


def _count_structured_entries(
    value: Any, container_keys: tuple[str, ...] = STRUCTURED_CONTAINER_KEYS
) -> int:
    """Count substantive entries across lists or nested structured JSON dicts."""
    if isinstance(value, list):
        return sum(1 for item in value if _flatten_text_values(item))
    if isinstance(value, dict):
        # 1) Prefer explicit list containers (items, microcopy_blocks, objections, etc.)
        best_list_len = 0
        for key in container_keys:
            sub = value.get(key)
            if isinstance(sub, list):
                cnt = sum(1 for item in sub if _flatten_text_values(item))
                if cnt > best_list_len:
                    best_list_len = cnt
            elif isinstance(sub, dict):
                cnt = sum(1 for v in sub.values() if _flatten_text_values(v))
                if cnt > best_list_len:
                    best_list_len = cnt
        if best_list_len > 0:
            return best_list_len
        # 2) Fallback: check any list-valued field on the object
        for k, v in value.items():
            if k not in STRUCTURED_META_KEYS and isinstance(v, list):
                cnt = sum(1 for item in v if _flatten_text_values(item))
                if cnt > best_list_len:
                    best_list_len = cnt
        if best_list_len > 0:
            return best_list_len
        # 3) Semantic-keyed dict (e.g., headline/subheadline/primary_cta/trust_proof/objection_microcopy)
        return sum(
            1
            for k, v in value.items()
            if k not in STRUCTURED_META_KEYS and _flatten_text_values(v)
        )
    return 0


def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", HTML_TAG_RE.sub(" ", text)).strip()


def _words(text: str) -> list[str]:
    return WORD_RE.findall(text)


def _extract_fields_map(result_dict: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(result_dict, dict):
        return {}
    if isinstance(result_dict.get("fields"), dict):
        return result_dict["fields"]
    if isinstance(result_dict.get("stage_fields"), dict):
        return result_dict["stage_fields"]
    # Fallback: treat top-level L*-* keys as fields map
    return {k: v for k, v in result_dict.items() if re.match(r"^L[1-7]-\d+$", str(k))}


def _extract_prose_parts(fields: dict[str, Any]) -> tuple[list[tuple[str, str]], str]:
    parts: list[tuple[str, str]] = []
    for fid in V3_PROSE_PART_IDS:
        val = fields.get(fid)
        if isinstance(val, str) and val.strip():
            parts.append((fid, val.strip()))
    if parts:
        assembled = "\n\n".join(text for _, text in parts)
        return parts, assembled
    return [], ""


def _compute_rhythm_stats(markdown_text: str) -> dict[str, Any]:
    if not markdown_text.strip():
        return {
            "section_count": 0,
            "sentence_count": 0,
            "single_sentence_section_ratio": 1.0,
            "sentence_len_std_words": 0.0,
            "mean_sentence_words": 0.0,
            "passive_sentence_ratio": 0.0,
        }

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
        sections = [p.strip() for p in re.split(r"\n\s*\n", markdown_text.strip()) if p.strip()]

    if not sections:
        sections = [markdown_text.strip()]

    sentence_lengths: list[int] = []
    single_sentence_sections = 0
    passive_sentences = 0

    for sec in sections:
        clean = re.sub(r"[#*_`>\[\]\(\)]", " ", sec)
        clean = re.sub(r"\s+", " ", clean).strip()
        sentences = [
            s.strip()
            for s in SENTENCE_SPLIT_RE.split(clean)
            if len(s.strip().split()) >= 2
        ]
        if len(sentences) <= 1:
            single_sentence_sections += 1
        for s in sentences:
            sentence_lengths.append(len(s.split()))
            if PASSIVE_VOICE_RE.search(s):
                passive_sentences += 1

    ratio = single_sentence_sections / len(sections)
    std_words = statistics.pstdev(sentence_lengths) if len(sentence_lengths) >= 2 else 0.0
    mean_words = statistics.mean(sentence_lengths) if sentence_lengths else 0.0
    passive_ratio = (passive_sentences / len(sentence_lengths)) if sentence_lengths else 0.0

    return {
        "section_count": len(sections),
        "sentence_count": len(sentence_lengths),
        "single_sentence_section_ratio": round(ratio, 4),
        "sentence_len_std_words": round(std_words, 4),
        "mean_sentence_words": round(mean_words, 2),
        "passive_sentence_ratio": round(passive_ratio, 4),
    }


def _extract_image_dimensions(obj: Any) -> list[tuple[int, int]]:
    dims: list[tuple[int, int]] = []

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
            for m in DIM_RE.finditer(node):
                dims.append((int(m.group(1)), int(m.group(2))))

    walk(obj)
    return dims


def _extract_domain_terms(text: str, extra_exclude: set[str] | None = None) -> Counter[str]:
    exclude = set(STOPWORDS)
    if extra_exclude:
        exclude |= {t.lower() for t in extra_exclude if t}
    counts: Counter[str] = Counter()
    for w in _words(text.lower()):
        if len(w) >= 4 and not w.isdigit() and w not in exclude:
            counts[w] += 1
    return counts


# ---------------------------------------------------------------------------
# 6 Dimension Scorers
# ---------------------------------------------------------------------------
def _score_hook_and_clarity(
    fields: dict[str, Any], keyword: str, location: str, content_type: str = "landing_page_sales"
) -> tuple[float, dict[str, Any], list[str]]:
    recs: list[str] = []
    is_editorial = content_type in EDITORIAL_TECHNICAL_CONTENT_TYPES
    hero = fields.get("L3-904")
    outline = fields.get("L3-901")
    part1 = fields.get("L4-901") if isinstance(fields.get("L4-901"), str) else ""
    meta_title = str(fields.get("L4-301") or "").strip()
    meta_desc = str(fields.get("L4-302") or "").strip()
    meta_slug = str(fields.get("L4-303") or "").strip()

    hero_text = _flatten_text_values(hero)
    hero_lower = hero_text.lower()
    kw_tokens = [t for t in _words(keyword.lower()) if len(t) >= 3]

    # 1) Above-the-fold promise & clarity (0-35) — archetype-aware
    hero_pts = 0.0
    hero_signals: list[str] = []
    if is_editorial:
        # Editorial / technical pages intentionally omit sales-only L3-904; evaluate SEO meta promise, L3-901 roadmap, and L4-901 heading framing
        if 1 <= len(meta_title) <= 60:
            hero_pts += 7.0
            hero_signals.append("seo_meta_title_ready")
            if not kw_tokens or any(t in meta_title.lower() for t in kw_tokens):
                hero_pts += 3.0
                hero_signals.append("meta_title_keyword_aligned")
        else:
            recs.append("Provide a concise L4-301 SEO title (<= 60 chars) aligned with the primary topic.")

        if 1 <= len(meta_desc) <= 160:
            hero_pts += 7.0
            hero_signals.append("seo_meta_description_ready")
            if not kw_tokens or any(t in meta_desc.lower() for t in kw_tokens):
                hero_pts += 3.0
                hero_signals.append("meta_desc_keyword_aligned")
        else:
            recs.append("Provide a crisp L4-302 meta description (<= 160 chars) stating the concrete reader takeaway.")

        outline_text = _flatten_text_values(outline)
        if outline_text.strip():
            hero_pts += 4.0
            if _count_structured_entries(outline) >= 3 or len(_words(outline_text)) >= 15:
                hero_pts += 4.0
                hero_signals.append("structured_master_outline")
        else:
            recs.append("Populate L3-901 (master_outline_multipart) to establish clear editorial/technical structure.")

        if part1.strip():
            has_heading = any(line.lstrip().startswith("#") for line in part1.splitlines()[:5])
            if has_heading or len(_words(part1)) >= 150:
                hero_pts += 7.0
                hero_signals.append("editorial_intro_framing")
    else:
        if hero_text.strip():
            hero_pts += 10.0
            if isinstance(hero, dict):
                summary_candidate = str(
                    hero.get("summary")
                    or hero.get("headline")
                    or hero.get("value_proposition")
                    or ""
                )
                summary_ok = len(_words(summary_candidate)) >= 5 or len(_words(hero_text)) >= 18
                entry_cnt = _count_structured_entries(hero)
                if summary_ok:
                    hero_pts += 7.0
                    hero_signals.append("concrete_summary")
                if entry_cnt >= 3:
                    hero_pts += 6.0
                    hero_signals.append("structured_hero_elements")
            else:
                if len(_words(hero_text)) >= 20:
                    hero_pts += 10.0
            if any(
                tok in hero_lower
                for tok in (
                    "cta", "book", "schedule", "request", "get ", "claim", "estimate",
                    "audit", "quote", "launch", "start", "try ", "sandbox", "benchmark",
                    "demo", "trial", "deploy", "sign up", "signup", "order",
                )
            ):
                hero_pts += 6.0
                hero_signals.append("actionable_cta")
            if any(
                tok in hero_lower
                for tok in (
                    "guarantee", "warranty", "verified", "licensed", "hour", "day",
                    "%", "$", "sla", "soc2", "soc 2", "hipaa", "iso", "p99", "ms",
                    "million", "1m", "free", "self-serve", "zero-trust", "terraform",
                    "no credit card", "before any commitment", "no sales",
                )
            ) or bool(CONCRETE_NUMBER_UNIT_RE.search(hero_text)):
                hero_pts += 6.0
                hero_signals.append("trust_or_metric_proof")
        else:
            recs.append("Populate L3-904 (three_second_confidence_hero) with an instant value promise, proof, and CTA.")

    # 2) BLUF opening clarity in Part 1 (0-35)
    opening_pts = 0.0
    part1_clean = re.sub(r"^#+\s+.*$", "", part1, flags=re.MULTILINE)
    part1_clean = LEADING_META_LINE_RE.sub("", part1_clean).strip()
    opening_words = _words(part1_clean)[:140]
    opening_text = " ".join(opening_words)
    first_sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(part1_clean) if s.strip()]
    lead_len = len(_words(first_sentences[0])) if first_sentences else 0

    if opening_words:
        opening_pts += 8.0
        if 3 <= lead_len <= 22:
            opening_pts += 10.0
        elif lead_len > 0:
            opening_pts += 4.0
            recs.append("Tighten the opening sentence of L4-901 to <= 22 words for 3-second clarity.")
        if CONCRETE_NUMBER_UNIT_RE.search(opening_text):
            opening_pts += 9.0
        else:
            recs.append("Include a concrete number, timeframe, or cost range in the first 120 words of L4-901.")
        if kw_tokens and any(t in opening_text.lower() for t in kw_tokens):
            opening_pts += 8.0
        elif meta_title and meta_desc:
            opening_pts += 4.0
    else:
        recs.append("Provide L4-901 (longform_part_01_intro_bluf) with an immediate BLUF opening.")

    # 3) Zero throat-clearing fluff (0-30)
    combined_opening = (hero_text + " " + meta_title + " " + meta_desc + " " + opening_text).lower()
    fluff_hits = [p for p in THROAT_CLEARING_PHRASES if p in combined_opening]
    generic_hits = [g for g in GENERIC_FILLER_MARKERS if g in combined_opening]
    if not hero_text.strip() and not opening_words and not meta_title:
        fluff_pts = 0.0
    else:
        fluff_pts = max(0.0, 30.0 - 10.0 * len(fluff_hits) - 12.0 * len(generic_hits))
    if fluff_hits:
        recs.append(f"Remove throat-clearing opener phrases in hero/intro: {fluff_hits}.")

    total = round(_clamp(hero_pts + opening_pts + fluff_pts), 2)
    details = {
        "archetype_mode": "editorial_technical" if is_editorial else "commercial_sales",
        "sales_hero_required": not is_editorial,
        "hero_present": bool(hero_text.strip()),
        "hero_signals": hero_signals,
        "lead_sentence_words": lead_len,
        "opening_has_concrete_metric": bool(CONCRETE_NUMBER_UNIT_RE.search(opening_text)),
        "throat_clearing_hits": fluff_hits,
        "generic_filler_hits": generic_hits,
        "meta_title_chars": len(meta_title),
        "meta_description_chars": len(meta_desc),
        "canonical_slug_valid": bool(SLUG_RE.match(meta_slug)) if meta_slug else False,
    }
    return total, details, recs


def _score_explanation_depth(
    fields: dict[str, Any],
) -> tuple[float, dict[str, Any], list[str]]:
    recs: list[str] = []
    _, prose = _extract_prose_parts(fields)
    total_words = len(_words(prose))
    if total_words < 50:
        recs.append("Produce substantive long-form prose in L4-901..L4-906 before scoring explanation depth.")
        return 0.0, {"total_words": total_words, "density_per_500_words": {}}, recs

    lower = prose.lower()
    scale = max(total_words / 500.0, 1.0)

    num_matches = CONCRETE_NUMBER_UNIT_RE.findall(prose)
    table_rows = len(MARKDOWN_TABLE_ROW_RE.findall(prose))
    code_blocks = len(FENCED_CODE_BLOCK_RE.findall(prose))
    example_markers = (
        "for example", "e.g.", "scenario", "case study", "worked example",
        "benchmark", "baseline", "before-and-after", "audit", "inspection",
        "tolerance", "phase one", "phase two", "step 1", "checklist",
        "decision matrix", "troubleshooting matrix", "verification route",
        "in production", "failure mode", "walkthrough", "snippet",
    )
    tradeoff_markers = (
        "trade-off", "tradeoff", "versus", " vs ", " vs.", "compared to",
        "when not to", "avoid when", "downside", "limitation", "depends on",
        "break-even", "roi", "three-year", "ownership cost", "instead of",
        "rather than", "wrong call", "at the expense of", "choosing between",
    )
    analogy_markers = (
        "think of", "similar to", "analogy", "just as", "works like",
        "acts like", "acts as a", "rule of thumb", "mental model", "akin to",
        "the difference between", "in practice", "mechanically", "picture a",
        "functions like", "behaves like", "in other words", "put plainly",
        "contrast this with",
    )

    ex_count = sum(lower.count(m) for m in example_markers) + (table_rows // 4) + code_blocks
    tr_count = sum(lower.count(m) for m in tradeoff_markers)
    an_count = sum(lower.count(m) for m in analogy_markers)

    num_per_500 = len(num_matches) / scale
    ex_per_500 = ex_count / scale
    tr_per_500 = tr_count / scale
    an_per_500 = an_count / scale

    structural_bonus = min(6.0, (2.0 if table_rows >= 4 else 0.0) + (2.0 if table_rows >= 10 else 0.0) + (2.0 if code_blocks >= 1 else 0.0))
    num_pts = min(30.0, (num_per_500 / 2.2) * 30.0 + structural_bonus)
    ex_pts = min(25.0, (ex_per_500 / 1.8) * 25.0)
    tr_pts = min(25.0, (tr_per_500 / 1.2) * 25.0)
    an_pts = min(20.0, (an_per_500 / 0.5) * 20.0)

    if num_per_500 < 2.0:
        recs.append("Increase concrete numbers, units, latency/throughput metrics, or pricing/ROI ranges (>= 2.2 per 500 words).")
    if tr_per_500 < 1.0:
        recs.append("Add explicit engineering/commercial trade-offs and 'when NOT to choose' decision criteria.")
    if an_per_500 < 0.4:
        recs.append("Add clear practitioner analogies or rules of thumb to anchor complex concepts.")

    total = round(_clamp(num_pts + ex_pts + tr_pts + an_pts), 2)
    details = {
        "total_words": total_words,
        "numbers_with_units_count": len(num_matches),
        "markdown_table_rows": table_rows,
        "code_blocks_count": code_blocks,
        "example_markers_count": ex_count,
        "tradeoff_markers_count": tr_count,
        "analogy_markers_count": an_count,
        "density_per_500_words": {
            "numbers_with_units": round(num_per_500, 2),
            "examples": round(ex_per_500, 2),
            "tradeoffs": round(tr_per_500, 2),
            "analogies": round(an_per_500, 2),
        },
    }
    return total, details, recs


def _score_persuasion_and_cro(
    fields: dict[str, Any], content_type: str = "landing_page_sales"
) -> tuple[float, dict[str, Any], list[str]]:
    recs: list[str] = []
    is_editorial = content_type in EDITORIAL_TECHNICAL_CONTENT_TYPES
    part1 = fields.get("L4-901") or ""
    part4 = fields.get("L4-904") or ""
    part6 = fields.get("L4-906") or ""

    if is_editorial:
        # Editorial / technical authority mode: evaluate L3-903 internal link bridges,
        # L4-904 proof density, L4-906 CTA/next-step clarity, and benefit/decision framing
        # without penalizing omitted sales-only L3-904 / L3-905 / L4-908.
        link_plan = fields.get("L3-903")
        link_text = _to_text(link_plan)
        link_lower = link_text.lower()
        part4_text = _to_text(part4)
        part4_lower = part4_text.lower()
        part6_text = _to_text(part6)
        part6_lower = part6_text.lower()

        # 1) Internal link bridges (L3-903, 0-25)
        link_pts = 0.0
        link_items_count = 0
        rich_link_items = 0
        if link_text.strip():
            link_pts += 8.0
            items = (
                link_plan.get("items")
                if isinstance(link_plan, dict) and isinstance(link_plan.get("items"), list)
                else (link_plan if isinstance(link_plan, list) else [])
            )
            link_items_count = len(items)
            if link_items_count >= 5:
                link_pts += 10.0
            elif link_items_count >= 3:
                link_pts += 6.0
            elif link_items_count >= 1:
                link_pts += 3.0
            for it in items:
                if isinstance(it, dict) and (it.get("href") or it.get("anchor_text") or it.get("intent_bridge")):
                    rich_link_items += 1
            if rich_link_items >= 3 or ("href" in link_lower and "anchor_text" in link_lower):
                link_pts += 7.0
            elif rich_link_items >= 1:
                link_pts += 3.5
            if any(g in link_lower for g in GENERIC_FILLER_MARKERS):
                link_pts = max(0.0, link_pts - 10.0)
                recs.append("Replace generic placeholder items in L3-903 with concrete contextual internal link bridges.")
        else:
            recs.append("Populate L3-903 (internal_linking_graph_plan) with >= 5 contextual internal link bridges.")

        # 2) Proof & technical authority density (L4-904, 0-30)
        proof_pts = 0.0
        p4_words = len(_words(part4_text))
        p4_metrics = CONCRETE_NUMBER_UNIT_RE.findall(part4_text)
        authority_cues = (
            "benchmark", "baseline", "audit", "worked example", "trade-off", "tradeoff",
            "break-even", "tolerance", "checklist", "sla", "compared to", "roi",
            "verification", "telemetry", "case study", "metric", "empirical",
        )
        p4_authority_hits = [c for c in authority_cues if c in part4_lower]
        if p4_words >= 200:
            proof_pts += 8.0
        elif p4_words >= 60:
            proof_pts += 4.0
        else:
            recs.append("Expand L4-904 (longform_part_04_proof_cases_data) with substantive benchmarks and worked examples.")
        if len(p4_metrics) >= 4:
            proof_pts += 10.0
        elif len(p4_metrics) >= 2:
            proof_pts += 6.0
        elif len(p4_metrics) >= 1:
            proof_pts += 3.0
        else:
            recs.append("Add verifiable numbers, units, and empirical benchmarks in L4-904.")
        proof_pts += min(12.0, len(p4_authority_hits) * 3.0)

        # 3) Next-step & CTA clarity (L4-906, 0-25)
        cta_pts = 0.0
        p6_words = len(_words(part6_text))
        next_step_cues = (
            "action plan", "next step", "checklist", "scorecard", "verify", "compare",
            "follow", "audit", "book", "schedule", "request", "download", "start",
            "evaluate", "implement", "benchmark", "phase one", "step 1", "before approving",
        )
        p6_next_hits = [c for c in next_step_cues if c in part6_lower]
        vague_cta_hits = sum(part6_lower.count(v) for v in ("click here", "submit form", "learn more"))
        if p6_words >= 100:
            cta_pts += 8.0
        elif p6_words >= 30:
            cta_pts += 4.0
        else:
            recs.append("Strengthen L4-906 (longform_part_06_conclusion_cta) with a clear synthesis and actionable next-step checklist.")
        cta_pts += min(17.0, len(p6_next_hits) * 4.5)
        if vague_cta_hits > 0:
            cta_pts = max(0.0, cta_pts - vague_cta_hits * 5.0)
            recs.append("Replace vague CTAs ('learn more', 'click here') in L4-906 with concrete next-step directives.")

        # 4) Benefit & decision framing across L4-901 / L4-904 / L4-906 (0-20)
        benefit_terms = (
            "so you can", "without ", "prevent", "protect", "eliminate", "reduce",
            "save ", "faster", "predictable", "avoid ", "cut ", "clarity", "zero blind spots",
        )
        benefit_source = (_to_text(part1)[:900] + " " + part4_text[:900] + " " + part6_text).lower()
        benefit_hits = [b.strip() for b in benefit_terms if b in benefit_source]
        benefit_pts = min(20.0, len(benefit_hits) * 4.5)
        if len(benefit_hits) < 3:
            recs.append("Frame reader outcomes and decision criteria explicitly across L4-901, L4-904, and L4-906.")

        total = round(_clamp(link_pts + proof_pts + cta_pts + benefit_pts), 2)
        details = {
            "archetype_mode": "editorial_technical",
            "internal_link_items_count": link_items_count,
            "rich_internal_link_items": rich_link_items,
            "l4_904_word_count": p4_words,
            "l4_904_proof_metrics_count": len(p4_metrics),
            "l4_904_authority_cues": p4_authority_hits,
            "l4_906_next_step_cues": p6_next_hits,
            "vague_cta_hits": vague_cta_hits,
            "benefit_framing_hits": benefit_hits,
        }
        return total, details, recs

    hero = fields.get("L3-904")
    offer = fields.get("L3-905")
    microcopy = fields.get("L4-908")

    micro_text = _flatten_text_values(microcopy)
    offer_text = _flatten_text_values(offer)
    hero_text = _flatten_text_values(hero)
    part6_text = _to_text(part6)
    combined = " ".join([hero_text, offer_text, micro_text, part6_text]).lower()

    # 1) Objection-snapping microcopy (0-30) — supports nested JSON keys & blocks
    micro_pts = 0.0
    micro_items_count = 0
    if micro_text.strip():
        micro_pts += 10.0
        micro_items_count = _count_structured_entries(microcopy)
        if micro_items_count >= 3:
            micro_pts += 10.0
        elif micro_items_count >= 1:
            micro_pts += 5.0
        obj_cues = (
            "no obligation", "no-obligation", "no hidden", "written", "cancel",
            "warranty", "guarantee", "pricing", "timeline", "inspection", "transparent",
            "before any commitment", "no commitment", "no sales", "self-serve",
            "free", "sandbox", "no credit card", "zero commitment", "risk-free",
            "try before", "verify", "soc2", "soc 2", "isolated", "instant",
            "on your own traffic", "no procurement",
        )
        micro_lower = micro_text.lower()
        hits = sum(1 for c in obj_cues if c in micro_lower)
        micro_pts += min(10.0, hits * 2.5)
        if any(g in micro_lower for g in GENERIC_FILLER_MARKERS):
            micro_pts = max(0.0, micro_pts - 12.0)
            recs.append("Replace generic placeholder items in L4-908 with real objection-snapping microcopy.")
    else:
        recs.append("Populate L4-908 (objection_snapping_microcopy) next to primary CTAs.")

    # 2) Risk reversal & commitment safety (0-25)
    risk_terms = (
        "guarantee", "warranty", "written", "fixed-price", "fixed price",
        "no-obligation", "no obligation", "zero hidden", "money-back",
        "refund", "credit", "sla", "backed by", "price lock", "cancel anytime",
        "before any commitment", "no commitment", "no sales", "self-serve",
        "free", "sandbox", "no credit card", "risk-free", "trial",
        "test on your own", "verify yourself", "check it yourself",
        "zero lock-in", "no lock-in", "soc2", "soc 2", "multi-tenant isolation",
    )
    risk_hits = [t for t in risk_terms if t in combined]
    risk_pts = min(25.0, len(risk_hits) * 6.5)
    if len(risk_hits) < 2:
        recs.append("Strengthen risk reversal in L3-905 and L4-908 (written warranty, self-serve sandbox/trial, fixed estimate, or SLA).")

    # 3) Clear CTA specificity (0-25) — service, commerce & SaaS/DevTools deliverables
    cta_action_re = re.compile(
        r"\b(book|schedule|request|claim|download|compare|get your|reserve|start|launch|try|run|spin up|deploy|provision|activate|open)\b"
        r".{0,55}"
        r"\b(audit|inspection|estimate|quote|plan|checklist|walkthrough|assessment|consultation|benchmark|sandbox|trial|demo|workspace|account|terraform|onboarding|deployment|hours?|minutes?|today|requests?|free)\b",
        re.IGNORECASE,
    )
    cta_matches = cta_action_re.findall(" ".join([hero_text, offer_text, micro_text, part6_text]))
    vague_cta_hits = sum(combined.count(v) for v in ("click here", "submit form", "learn more"))
    cta_pts = min(25.0, len(cta_matches) * 8.5)
    if vague_cta_hits > 0:
        cta_pts = max(0.0, cta_pts - vague_cta_hits * 5.0)
        recs.append("Replace vague CTAs ('learn more', 'click here') with specific action + deliverable CTAs.")
    if not cta_matches:
        recs.append("Add specific CTA pairs (action verb + concrete deliverable/timeframe) in L3-904, L3-905, and L4-906.")

    # 4) Benefit-before-feature framing (0-20)
    benefit_terms = (
        "so you can", "without ", "prevent", "protect", "eliminate", "reduce",
        "save ", "faster", "predictable", "avoid ", "peace of mind", "cut ",
        "holds under load", "before load reaches", "reliability", "visibility",
        "stop ", "trust boundary", "scale",
    )
    benefit_source = (hero_text + " " + offer_text + " " + _to_text(part1)[:900] + " " + part6_text).lower()
    benefit_hits = [b.strip() for b in benefit_terms if b in benefit_source]
    benefit_pts = min(20.0, len(benefit_hits) * 4.5)
    if len(benefit_hits) < 3:
        recs.append("Lead offers and hero copy with customer outcomes/benefits before technical features.")

    total = round(_clamp(micro_pts + risk_pts + cta_pts + benefit_pts), 2)
    details = {
        "archetype_mode": "commercial_sales",
        "microcopy_items_count": micro_items_count,
        "risk_reversal_hits": risk_hits,
        "specific_cta_count": len(cta_matches),
        "vague_cta_hits": vague_cta_hits,
        "benefit_framing_hits": benefit_hits,
    }
    return total, details, recs


def _score_human_rhythm(
    fields: dict[str, Any],
) -> tuple[float, dict[str, Any], list[str]]:
    recs: list[str] = []
    _, prose = _extract_prose_parts(fields)
    if not prose.strip():
        recs.append("No long-form prose found for rhythm evaluation.")
        return 0.0, {"sentence_count": 0}, recs

    rhythm = _compute_rhythm_stats(prose)
    std_w = rhythm["sentence_len_std_words"]
    ratio = rhythm["single_sentence_section_ratio"]
    passive_ratio = rhythm["passive_sentence_ratio"]

    # 1) Sentence-length variance std_dev >= 4 (0-30)
    if std_w >= 6.0:
        std_pts = 30.0
    elif std_w >= 4.0:
        std_pts = 22.0 + ((std_w - 4.0) / 2.0) * 8.0
    else:
        std_pts = max(0.0, (std_w / 4.0) * 18.0)
        recs.append(f"Increase sentence-length variance (current std_dev={std_w:.2f}, target >= 4.0 words).")

    # 2) Anti-chunking single_sentence_section_ratio <= 0.20 (0-25)
    if ratio <= 0.10:
        chunk_pts = 25.0
    elif ratio <= 0.20:
        chunk_pts = 18.0 + ((0.20 - ratio) / 0.10) * 7.0
    else:
        chunk_pts = max(0.0, 15.0 * (1.0 - min(1.0, (ratio - 0.20) / 0.60)))
        recs.append(f"Consolidate isolated 1-sentence sections (ratio={ratio:.3f}, target <= 0.20).")

    # 3) Zero AI-slop clichés (0-25)
    full_text_lower = " ".join([
        prose,
        _to_text(fields.get("L3-904")),
        _to_text(fields.get("L4-907")),
        _to_text(fields.get("L4-908")),
        _to_text(fields.get("L5-910")),
    ]).lower()
    core_slop = [t for t in CORE_AI_SLOP_PHRASES if t in full_text_lower]
    ext_slop = [t for t in EXTENDED_AI_SLOP_PHRASES if t in full_text_lower]
    slop_pts = max(0.0, 25.0 - 12.5 * len(core_slop) - 5.0 * len(ext_slop))
    if core_slop or ext_slop:
        recs.append(f"Eliminate AI-slop clichés: core={core_slop}, extended={ext_slop}.")

    # 4) Active voice strength (0-20)
    if passive_ratio <= 0.15:
        active_pts = 20.0
    elif passive_ratio <= 0.30:
        active_pts = 20.0 - ((passive_ratio - 0.15) / 0.15) * 10.0
    else:
        active_pts = max(0.0, 10.0 - (passive_ratio - 0.30) * 20.0)
        recs.append(f"Convert passive constructions to active voice (passive_ratio={passive_ratio:.2f}).")

    total = round(_clamp(std_pts + chunk_pts + slop_pts + active_pts), 2)
    details = {
        **rhythm,
        "core_ai_slop_hits": core_slop,
        "extended_ai_slop_hits": ext_slop,
    }
    return total, details, recs


def _score_faq_grounding(
    fields: dict[str, Any], keyword: str, location: str
) -> tuple[float, dict[str, Any], list[str]]:
    recs: list[str] = []
    faq_raw = fields.get("L4-907")
    if not faq_raw:
        recs.append("Populate L4-907 (faq_human_ux_section) grounded in Parts 01-06.")
        return 0.0, {
            "faq_count": 0,
            "substantive_faq_count": 0,
            "grounded_faq_count": 0,
            "parts_available": [],
            "parts_referenced": [],
            "filler_hits": [],
        }, recs

    items: list[Any] = []
    if isinstance(faq_raw, dict):
        if isinstance(faq_raw.get("items"), list):
            items = faq_raw["items"]
        elif isinstance(faq_raw.get("faqs"), list):
            items = faq_raw["faqs"]
    elif isinstance(faq_raw, list):
        items = faq_raw

    faq_count = len(items)
    faq_text = _to_text(faq_raw)
    faq_lower = faq_text.lower()

    # 1) FAQ depth & count (0-25)
    if faq_count >= 10:
        count_pts = 25.0
    elif faq_count >= 5:
        count_pts = 14.0 + ((faq_count - 5) / 5.0) * 11.0
    else:
        count_pts = max(0.0, faq_count * 2.5)
        recs.append(f"Expand L4-907 to 10-15 deep FAQs (currently {faq_count}).")

    # 2) Direct grounding in Parts 01-06 (L4-901..L4-906) (0-50)
    exclude = set(_words(keyword.lower())) | set(_words(location.lower()))
    part_ids = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
    part_vocab: dict[str, set[str]] = {}
    for pid in part_ids:
        pval = fields.get(pid)
        if isinstance(pval, str) and pval.strip():
            counts = _extract_domain_terms(pval, extra_exclude=exclude)
            # Top 25 distinctive terms from this part
            part_vocab[pid] = {term for term, _ in counts.most_common(25)}

    parts_covered: list[str] = []
    for pid, terms in part_vocab.items():
        overlap = [t for t in terms if t in faq_lower]
        if len(overlap) >= 3:
            parts_covered.append(pid)

    all_part_terms = set().union(*part_vocab.values()) if part_vocab else set()
    grounded_items = 0
    substantive_items = 0
    answer_signatures: list[str] = []
    for it in items:
        it_text = _to_text(it)
        it_lower = it_text.lower()
        if len(_words(it_text)) >= 18:
            substantive_items += 1
        if all_part_terms and sum(1 for t in all_part_terms if t in it_lower) >= 2:
            grounded_items += 1
        answer_signatures.append(" ".join(_words(it_lower)[:12]))

    if part_vocab:
        part_cov_ratio = len(parts_covered) / len(part_vocab)
        item_ground_ratio = (grounded_items / faq_count) if faq_count else 0.0
        grounding_pts = (part_cov_ratio * 25.0) + (item_ground_ratio * 25.0)
        if part_cov_ratio < 0.8:
            missing_parts = sorted(set(part_vocab.keys()) - set(parts_covered))
            recs.append(f"Ground L4-907 FAQs more explicitly in upstream parts: {missing_parts}.")
    else:
        grounding_pts = 15.0 if substantive_items >= 5 else 0.0
        recs.append("L4-901..L4-906 absent; cannot verify full cross-part FAQ grounding.")

    # 3) Zero generic filler & lexical diversity (0-25)
    filler_hits = [g for g in GENERIC_FILLER_MARKERS if g in faq_lower]
    unique_sigs = len(set(answer_signatures))
    diversity_ratio = (unique_sigs / faq_count) if faq_count else 0.0
    substantive_ratio = (substantive_items / faq_count) if faq_count else 0.0
    filler_pts = max(
        0.0,
        (12.5 * diversity_ratio) + (12.5 * substantive_ratio) - (10.0 * len(filler_hits)),
    )
    if filler_hits:
        recs.append(f"Remove generic filler in L4-907 FAQs: {filler_hits}.")

    total = round(_clamp(count_pts + grounding_pts + filler_pts), 2)
    details = {
        "faq_count": faq_count,
        "substantive_faq_count": substantive_items,
        "grounded_faq_count": grounded_items,
        "parts_available": sorted(part_vocab.keys()),
        "parts_referenced": parts_covered,
        "filler_hits": filler_hits,
    }
    return total, details, recs


def _score_media_and_voice_cohesion(
    fields: dict[str, Any], keyword: str, location: str, content_type: str = "landing_page_sales"
) -> tuple[float, dict[str, Any], list[str]]:
    recs: list[str] = []
    is_editorial = content_type in EDITORIAL_TECHNICAL_CONTENT_TYPES
    expected_media_ids = V3_EDITORIAL_MEDIA_IDS if is_editorial else V3_L5_MEDIA_IDS
    image_field_ids = (
        ("L5-901", "L5-902", "L5-903", "L5-904", "L5-906", "L5-909")
        if is_editorial
        else ("L4-911", "L5-901", "L5-902", "L5-903", "L5-904", "L5-905", "L5-906", "L5-909")
    )
    present_image_fields = [fid for fid in image_field_ids if fid in fields and fields[fid]]

    # 1) 500x500 resolution floor (0-25)
    all_dims: list[tuple[int, int]] = []
    for fid in present_image_fields:
        all_dims.extend(_extract_image_dimensions(fields[fid]))
    bad_dims = [(w, h) for (w, h) in all_dims if w < 500 or h < 500 or (w * h) < 250000]
    if all_dims and not bad_dims:
        res_pts = 25.0
    elif all_dims:
        good_ratio = (len(all_dims) - len(bad_dims)) / len(all_dims)
        res_pts = 25.0 * good_ratio
        recs.append(f"Fix {len(bad_dims)} image spec(s) violating the 500x500px minimum floor: {bad_dims[:5]}.")
    else:
        res_pts = 0.0
        recs.append("No >=500x500px image dimensions found across active L5 image columns.")

    # 2) Negative prompt coverage (0-20)
    neg_candidates = (
        ("L5-901", "L5-902", "L5-903", "L5-904", "L5-906", "L5-909")
        if is_editorial
        else ("L5-901", "L5-902", "L5-903", "L5-904", "L5-905", "L5-906", "L5-909")
    )
    neg_targets = [fid for fid in neg_candidates if fid in fields]
    neg_tokens = ("negative", "exclude", "avoid", "no text")
    neg_ok_count = sum(
        1 for fid in neg_targets if any(tok in _to_text(fields[fid]).lower() for tok in neg_tokens)
    )
    if neg_targets:
        neg_pts = 20.0 * (neg_ok_count / len(neg_targets))
        if neg_ok_count < len(neg_targets):
            recs.append(f"Ensure all media specs include negative prompt constraints ({neg_ok_count}/{len(neg_targets)}).")
    else:
        neg_pts = 0.0
        recs.append("Missing L5-* media prompt specs with negative constraints.")

    # 3) SSML / Fish Audio TTS prosody & voice readiness (0-25)
    voice_raw = _to_text(fields.get("L5-910", ""))
    voice_lower = voice_raw.lower()
    casting_raw = _to_text(fields.get("L5-911", ""))
    casting_lower = casting_raw.lower()
    audio_raw = _to_text(fields.get("L5-912", ""))
    audio_lower = audio_raw.lower()

    ssml_break_count = len(re.findall(r"<break\b|\[pause\]", voice_lower))
    fish_inline_tags = FISH_AUDIO_INLINE_TAG_RE.findall(voice_raw)
    effective_break_count = ssml_break_count + len(fish_inline_tags)
    has_speak = "<speak" in voice_lower
    has_pacing = (
        "wpm" in voice_lower
        or "tone" in voice_lower
        or "lufs" in voice_lower
        or "speed" in casting_lower
        or "wpm" in casting_lower
        or len(fish_inline_tags) > 0
    )
    voice_slop = [t for t in CORE_AI_SLOP_PHRASES if t in voice_lower]
    tts_combined = f"{voice_raw}\n{casting_raw}\n{audio_raw}"
    legacy_paid_tts = bool(LEGACY_PAID_TTS_RE.search(tts_combined))
    fish_profile_hits = [tok for tok in FISH_AUDIO_PROFILE_TOKENS if tok in casting_lower or tok in voice_lower]
    loudness_lufs_present = bool(re.search(r"-1[34](?:\.\d+)?\s*lufs|\"loudness_target_lufs\"\s*:\s*-1[34]", f"{voice_lower} {audio_lower}"))

    if voice_raw.strip():
        voice_pts = 8.0
        if has_speak or len(fish_inline_tags) > 0:
            voice_pts += 5.0
        voice_pts += min(8.0, effective_break_count * 2.5)
        if has_pacing:
            voice_pts += 4.0
        if voice_slop:
            voice_pts = max(0.0, voice_pts - 10.0)
            recs.append(f"Remove AI-slop terms from L5-910 voiceover script: {voice_slop}.")
        if effective_break_count < 2:
            recs.append("Add >= 2 explicit SSML <break>/[pause] or Fish Audio inline prosody/pause tags in L5-910.")
        if legacy_paid_tts:
            voice_pts = max(0.0, voice_pts - 10.0)
            recs.append("Replace legacy paid TTS references in L5-910..L5-912 with Fish Audio tts_tier profiles (s2.1-pro / drama-3).")
    else:
        voice_pts = 0.0
        recs.append("Missing L5-910 (voiceover_full_script_ssml).")

    # 4) Cross-modal alignment with body copy across v3 L5-901..L5-914 (0-30)
    _, prose = _extract_prose_parts(fields)
    kw_tokens = set(_words(keyword.lower()))
    loc_tokens = {t for t in _words(location.lower()) if t != "global"}
    body_vocab = set(
        t for t, _ in _extract_domain_terms(prose, extra_exclude=set()).most_common(35)
    ) | kw_tokens | loc_tokens

    cohesion_targets = [
        fid for fid in expected_media_ids
        if fid in fields and _to_text(fields[fid]).strip()
    ]
    aligned_count = 0
    for fid in cohesion_targets:
        ftext = _to_text(fields[fid]).lower()
        overlap = sum(1 for t in body_vocab if len(t) >= 4 and t in ftext)
        if overlap >= 2 or (len(kw_tokens) >= 1 and all(t in ftext for t in kw_tokens if len(t) >= 3)):
            aligned_count += 1

    if cohesion_targets and body_vocab:
        align_pts = 30.0 * (aligned_count / len(cohesion_targets))
        if aligned_count < len(cohesion_targets):
            recs.append(f"Align all active L5 media/voice prompts with body copy entities ({aligned_count}/{len(cohesion_targets)}).")
    else:
        align_pts = 0.0

    total = round(_clamp(res_pts + neg_pts + voice_pts + align_pts), 2)
    details = {
        "archetype_mode": "editorial_technical" if is_editorial else "commercial_sales",
        "expected_media_columns": len(expected_media_ids),
        "active_media_columns_present": len(cohesion_targets),
        "image_dimensions_checked": len(all_dims),
        "below_500x500_violations": bad_dims,
        "negative_prompt_coverage": f"{neg_ok_count}/{len(neg_targets)}",
        "voiceover_break_markers": effective_break_count,
        "voiceover_ssml_break_markers": ssml_break_count,
        "voiceover_fish_audio_inline_tags": len(fish_inline_tags),
        "voiceover_has_speak_tag": has_speak,
        "voiceover_has_pacing_cues": has_pacing,
        "fish_audio_tts_profile": {
            "l5_911_present": bool(casting_raw.strip()),
            "l5_912_present": bool(audio_raw.strip()),
            "fish_audio_inline_tags_count": len(fish_inline_tags),
            "fish_audio_profile_hits": fish_profile_hits,
            "fish_audio_profile_detected": len(fish_profile_hits) > 0,
            "legacy_paid_tts_detected": legacy_paid_tts,
            "loudness_lufs_cue_present": loudness_lufs_present,
        },
        "cross_modal_aligned_fields": f"{aligned_count}/{len(cohesion_targets)}",
    }
    return total, details, recs


# ---------------------------------------------------------------------------
# Site-DNA & Dynamic Skeleton Alignment Evaluator
# ---------------------------------------------------------------------------
def _extract_site_dna_anchors(
    fields: dict[str, Any], keyword: str, location: str
) -> dict[str, Any]:
    """Extract subject-independent entity/topic/keyword anchors from L1-000, L1-903, L1-905."""
    l1_000 = fields.get("L1-000")
    l1_903 = fields.get("L1-903")
    l1_904 = fields.get("L1-904")
    l1_905 = fields.get("L1-905")

    source_present = {
        "L1-000": bool(_to_text(l1_000).strip()),
        "L1-903": bool(_to_text(l1_903).strip()),
        "L1-905": bool(_to_text(l1_905).strip()),
    }

    phrases_raw: list[str] = []
    if keyword.strip():
        phrases_raw.append(keyword.strip())
    if isinstance(l1_000, dict):
        for k in ("main_keyword", "primary_topic"):
            v = l1_000.get(k)
            if isinstance(v, str) and v.strip():
                phrases_raw.append(v.strip())
        if isinstance(l1_000.get("topics"), list):
            for t in l1_000["topics"]:
                if isinstance(t, str) and t.strip():
                    phrases_raw.append(t.strip())
    if isinstance(l1_904, dict):
        pt = l1_904.get("primary_topic")
        if isinstance(pt, str) and pt.strip():
            phrases_raw.append(pt.strip())
        if isinstance(l1_904.get("topics"), list):
            for t in l1_904["topics"]:
                if isinstance(t, str) and t.strip():
                    phrases_raw.append(t.strip())

    # Deduplicate phrases preserving order
    seen_phrases: set[str] = set()
    core_subject_phrases: list[str] = []
    for p in phrases_raw:
        norm = re.sub(r"\s+", " ", p.lower()).strip()
        if norm and norm not in seen_phrases:
            seen_phrases.add(norm)
            core_subject_phrases.append(norm)

    exclude_all = STOPWORDS | SITE_DNA_BOILERPLATE_WORDS
    # Priority 1: tokens from core_subject_phrases (len >= 3)
    ranked_terms: list[str] = []
    seen_terms: set[str] = set()
    for p in core_subject_phrases:
        for tok in _words(p):
            if len(tok) >= 3 and not tok.isdigit() and tok not in STOPWORDS and tok not in seen_terms:
                seen_terms.add(tok)
                ranked_terms.append(tok)

    # Priority 2: distinctive tokens from L1-000, L1-903, L1-905 text
    dna_texts: list[str] = []
    if isinstance(l1_000, dict):
        for k in ("overall_site_description", "desired_outcome", "source_notes"):
            v = l1_000.get(k)
            if isinstance(v, str) and v.strip():
                dna_texts.append(v)
    elif isinstance(l1_000, str) and l1_000.strip():
        dna_texts.append(l1_000)

    if _to_text(l1_903).strip():
        dna_texts.append(_to_text(l1_903))

    if isinstance(l1_905, dict):
        for k in (
            "inferred_subject_vertical",
            "adapted_system_directive",
            "adapted_prompt_framing",
            "brand_voice_and_persona",
            "visual_style_seed",
        ):
            v = l1_905.get(k)
            if isinstance(v, str) and v.strip():
                dna_texts.append(v)
    elif _to_text(l1_905).strip():
        dna_texts.append(_to_text(l1_905))

    dna_counts = _extract_domain_terms(" ".join(dna_texts), extra_exclude=exclude_all)
    for term, _ in dna_counts.most_common(20):
        if term not in seen_terms:
            seen_terms.add(term)
            ranked_terms.append(term)

    return {
        "source_fields_present": source_present,
        "core_subject_phrases": core_subject_phrases,
        "anchor_terms": ranked_terms[:20],
        "location_tokens": [
            t for t in _words(location.lower())
            if len(t) >= 3 and t not in STOPWORDS and t != "global"
        ],
    }


def _text_matches_site_dna(
    text: str,
    core_phrases: list[str],
    anchor_terms: list[str],
) -> tuple[bool, list[str]]:
    lower = text.lower()
    matched_phrases = [p for p in core_phrases if p in lower]
    matched_terms = [t for t in anchor_terms if t in lower]
    if not core_phrases and not anchor_terms:
        return bool(lower.strip()), []
    if matched_phrases:
        return True, matched_terms or matched_phrases
    min_needed = 1 if len(anchor_terms) <= 2 else 2
    return len(matched_terms) >= min_needed, matched_terms


def _score_site_dna_and_skeleton_alignment(
    fields: dict[str, Any], keyword: str, location: str
) -> tuple[float, dict[str, Any], list[str]]:
    """
    Verify L1-000 (excel_base_brief), L1-903 (overall_site_description), and L1-905
    (dynamic_site_dna_and_prompt_adapter) entities/topics/keywords permeate:
      - Parts 01-06 (L4-901..L4-906)
      - Page-grounded FAQs (L4-907)
      - JSON-LD @graph (L4-910)
      - Media & voice prompts (L5-901..L5-914)
    Flags any off-subject drift and unresolved {{...}} skeleton placeholders.
    """
    recs: list[str] = []
    anchors = _extract_site_dna_anchors(fields, keyword, location)
    source_present = anchors["source_fields_present"]
    core_phrases = anchors["core_subject_phrases"]
    anchor_terms = anchors["anchor_terms"]

    unresolved_slots: list[dict[str, Any]] = []
    drift_flags: list[dict[str, Any]] = []

    def _scan_unresolved(fid: str, text: str) -> None:
        hits = UNRESOLVED_SLOT_RE.findall(text)
        if hits:
            unresolved_slots.append({"field_id": fid, "slots": sorted(set(hits))[:10]})

    # 1) Parts 01-06 (L4-901..L4-906) -> up to 35 pts
    part_ids = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
    present_parts = [fid for fid in part_ids if isinstance(fields.get(fid), str) and fields[fid].strip()]
    aligned_parts = 0
    drifted_parts: list[str] = []
    for fid in present_parts:
        txt = fields[fid]
        _scan_unresolved(fid, txt)
        ok, _ = _text_matches_site_dna(txt, core_phrases, anchor_terms)
        if ok:
            aligned_parts += 1
        else:
            drifted_parts.append(fid)

    if present_parts:
        parts_ratio = aligned_parts / len(present_parts)
        parts_pts = 35.0 * parts_ratio
        if drifted_parts:
            drift_flags.append({
                "group": "parts_01_06",
                "severity": "high" if parts_ratio < 0.5 else "medium",
                "drifted_fields": drifted_parts,
                "missing_anchors": anchor_terms[:8],
                "detail": f"{len(drifted_parts)}/{len(present_parts)} long-form parts drifted off Site-DNA subject.",
            })
            recs.append(f"Re-anchor drifted long-form parts {drifted_parts} to Site-DNA topics/entities from L1-000/L1-903/L1-905.")
    else:
        parts_ratio = 0.0
        parts_pts = 0.0
        recs.append("L4-901..L4-906 missing; cannot confirm Site-DNA permeation across long-form parts.")

    # 2) Page-grounded FAQs (L4-907) -> up to 20 pts
    faq_val = fields.get("L4-907")
    faq_text = _to_text(faq_val)
    faq_present = bool(faq_text.strip())
    faq_aligned = False
    faq_matched: list[str] = []
    if faq_present:
        _scan_unresolved("L4-907", faq_text)
        faq_aligned, faq_matched = _text_matches_site_dna(faq_text, core_phrases, anchor_terms)
        faq_pts = 20.0 if faq_aligned else 0.0
        if not faq_aligned:
            drift_flags.append({
                "group": "faq_l4_907",
                "severity": "high",
                "drifted_fields": ["L4-907"],
                "missing_anchors": anchor_terms[:8],
                "detail": "L4-907 FAQs do not reference Site-DNA subject entities/keywords from L1-000/L1-903/L1-905.",
            })
            recs.append("Ground L4-907 FAQs in L1-000/L1-903/L1-905 Site-DNA entities and page topics.")
    else:
        faq_pts = 0.0

    # 3) JSON-LD @graph (L4-910) -> up to 20 pts
    schema_val = fields.get("L4-910")
    schema_text = _to_text(schema_val)
    schema_present = bool(schema_text.strip())
    schema_aligned = False
    schema_matched: list[str] = []
    retired_schema = False
    if schema_present:
        _scan_unresolved("L4-910", schema_text)
        schema_aligned, schema_matched = _text_matches_site_dna(schema_text, core_phrases, anchor_terms)
        retired_schema = bool(RETIRED_SCHEMA_RE.search(schema_text))
        schema_pts = 20.0 if (schema_aligned and not retired_schema) else (8.0 if schema_aligned else 0.0)
        if not schema_aligned:
            drift_flags.append({
                "group": "json_ld_l4_910",
                "severity": "high",
                "drifted_fields": ["L4-910"],
                "missing_anchors": anchor_terms[:8],
                "detail": "L4-910 JSON-LD @graph lacks Site-DNA subject entities/keywords.",
            })
            recs.append("Align L4-910 JSON-LD @graph entities with L1-000/L1-903/L1-905 Site-DNA.")
        if retired_schema:
            recs.append("Strip retired FAQPage/HowTo schema types from L4-910 JSON-LD @graph.")
    else:
        schema_pts = 0.0

    # 4) Media & Voice Prompts (L5-901..L5-914) -> up to 25 pts
    media_ids = tuple(f"L5-{n}" for n in range(901, 915))
    present_media = [fid for fid in media_ids if fid in fields and _to_text(fields[fid]).strip()]
    aligned_media = 0
    drifted_media: list[str] = []
    for fid in present_media:
        mtxt = _to_text(fields[fid])
        _scan_unresolved(fid, mtxt)
        ok, _ = _text_matches_site_dna(mtxt, core_phrases, anchor_terms)
        if ok:
            aligned_media += 1
        else:
            drifted_media.append(fid)

    if present_media:
        media_ratio = aligned_media / len(present_media)
        media_pts = 25.0 * media_ratio
        if drifted_media:
            drift_flags.append({
                "group": "media_l5_901_914",
                "severity": "high" if media_ratio < 0.5 else "medium",
                "drifted_fields": drifted_media,
                "missing_anchors": anchor_terms[:8],
                "detail": f"{len(drifted_media)}/{len(present_media)} media/voice columns drifted off Site-DNA subject.",
            })
            recs.append(f"Align drifted media/voice columns {drifted_media[:6]} with L1-905 visual_style_seed and Site-DNA.")
    else:
        media_ratio = 0.0
        media_pts = 0.0

    # Penalties for unresolved skeleton slots & missing L1 Site-DNA anchors
    slot_penalty = min(30.0, len(unresolved_slots) * 10.0)
    if unresolved_slots:
        recs.append(
            f"Hydrate unresolved skeleton placeholders in {[u['field_id'] for u in unresolved_slots[:6]]}."
        )

    high_drift_count = sum(1 for f in drift_flags if f["severity"] == "high")
    drift_penalty = min(30.0, high_drift_count * 10.0)

    raw_score = parts_pts + faq_pts + schema_pts + media_pts - slot_penalty - drift_penalty
    site_dna_score = round(_clamp(raw_score), 2)

    missing_sources = [k for k, v in source_present.items() if not v]
    report = {
        "site_dna_alignment_score": site_dna_score,
        "aligned": site_dna_score >= 80.0 and high_drift_count == 0 and len(unresolved_slots) == 0,
        "source_fields_present": source_present,
        "missing_site_dna_sources": missing_sources,
        "core_subject_phrases": core_phrases,
        "anchor_terms": anchor_terms,
        "group_coverage": {
            "parts_01_06": {
                "present": len(present_parts),
                "aligned": aligned_parts,
                "coverage_ratio": round(parts_ratio, 4),
                "drifted_fields": drifted_parts,
            },
            "faq_l4_907": {
                "present": faq_present,
                "aligned": faq_aligned,
                "matched_terms": faq_matched[:10],
            },
            "json_ld_l4_910": {
                "present": schema_present,
                "aligned": schema_aligned,
                "matched_terms": schema_matched[:10],
                "retired_schema_detected": retired_schema,
            },
            "media_l5_901_914": {
                "present": len(present_media),
                "aligned": aligned_media,
                "coverage_ratio": round(media_ratio, 4),
                "drifted_fields": drifted_media,
            },
        },
        "unresolved_skeleton_slots": unresolved_slots,
        "off_subject_drift_detected": len(drift_flags) > 0,
        "off_subject_drift_flags": drift_flags,
    }
    return site_dna_score, report, recs


# ---------------------------------------------------------------------------
# L6 Deterministic Tool & Publish Readiness Evaluator (v3 60-Column Spine)
# ---------------------------------------------------------------------------
def _parse_json_or_dict(val: Any) -> dict[str, Any] | None:
    if isinstance(val, dict):
        return val
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return None
    return None


def _score_l6_deterministic_and_publish_readiness(
    fields: dict[str, Any], content_type: str
) -> tuple[float, dict[str, Any], list[str]]:
    """
    Evaluate the v3 60-column SEO meta + deterministic L6 publish-readiness spine:
      - L4-301..L4-303: seo_meta_title (<=60), seo_meta_description (<=160), canonical_url_slug
      - L4-909: deterministic anti_chunking_rhythm_score
      - L6-901: deterministic ssr_raw_html_parity_check (>=0.90)
      - L6-902: deterministic cwv_field_p75_bundle (accepts honest PRE_PUBLISH_NO_FIELD_RUM OR passing real RUM p75)
      - L6-903: deterministic shopify_web_pixel_audit (commercial templates; accepts honest PRE_PUBLISH_AWAITING_STORE_EVENTS OR real variance < 2.0%)
      - L6-501: judge_tier editorial_and_factual_quality_report
      - L6-502: deterministic unified_publish_manifest
      - L6-515: deterministic multimodal_asset_production_queue
    """
    recs: list[str] = []
    honest_pre_publish_nodes: list[str] = []
    failed_nodes: list[dict[str, Any]] = []
    earned = 0.0
    possible = 0.0

    # 1) L4-301..L4-303 SEO meta & slug spine (15 pts)
    possible += 15.0
    title = str(fields.get("L4-301") or "").strip()
    desc = str(fields.get("L4-302") or "").strip()
    slug = str(fields.get("L4-303") or "").strip()
    t_ok = 1 <= len(title) <= 60
    d_ok = 1 <= len(desc) <= 160
    s_ok = bool(slug and SLUG_RE.match(slug))
    earned += (5.0 if t_ok else 0.0) + (5.0 if d_ok else 0.0) + (5.0 if s_ok else 0.0)
    if not t_ok:
        failed_nodes.append({"field_id": "L4-301", "reason": f"meta title length={len(title)} (required 1..60)"})
    if not d_ok:
        failed_nodes.append({"field_id": "L4-302", "reason": f"meta description length={len(desc)} (required 1..160)"})
    if not s_ok:
        failed_nodes.append({"field_id": "L4-303", "reason": f"invalid canonical slug '{slug}'"})

    # 2) L6-901 SSR raw HTML parity check (20 pts)
    possible += 20.0
    l6_901 = _parse_json_or_dict(fields.get("L6-901"))
    l6_901_cov = None
    l6_901_ok = False
    if l6_901 is not None:
        raw_cov = l6_901.get("ssr_token_coverage", l6_901.get("token_coverage"))
        if isinstance(raw_cov, (int, float)):
            l6_901_cov = float(raw_cov)
            l6_901_ok = l6_901_cov >= 0.90
    if l6_901_ok:
        earned += 20.0
    else:
        failed_nodes.append({
            "field_id": "L6-901",
            "reason": f"ssr_token_coverage={l6_901_cov} (required >= 0.90)",
        })
        recs.append("Ensure deterministic L6-901 SSR HTML parity reaches >= 0.90 token coverage.")

    # 3) L6-902 CWV field p75 bundle — honest pre-publish OR passing real RUM (20 pts)
    possible += 20.0
    l6_902 = _parse_json_or_dict(fields.get("L6-902"))
    l6_902_status = "MISSING"
    l6_902_ok = False
    if l6_902 is not None:
        t_stat = str(l6_902.get("telemetry_status") or "").strip().upper()
        inp = l6_902.get("inp_p75_ms")
        lcp = l6_902.get("lcp_p75_ms")
        cls_v = l6_902.get("cls_p75")
        if t_stat in HONEST_CWV_PRE_PUBLISH_STATUSES:
            l6_902_ok = True
            l6_902_status = t_stat
            honest_pre_publish_nodes.append("L6-902")
        elif all(isinstance(v, (int, float)) for v in (inp, lcp, cls_v)):
            l6_902_ok = float(inp) <= 200.0 and float(lcp) <= 2500.0 and float(cls_v) <= 0.10
            l6_902_status = "REAL_RUM_PASS" if l6_902_ok else "REAL_RUM_FAIL"
        else:
            l6_902_status = "INVALID_PAYLOAD"
    if l6_902_ok:
        earned += 20.0
    else:
        failed_nodes.append({"field_id": "L6-902", "reason": f"CWV bundle status={l6_902_status}"})
        recs.append("Emit honest PRE_PUBLISH_NO_FIELD_RUM or passing real RUM p75 CWV metrics (INP<=200ms, LCP<=2500ms, CLS<=0.10) on L6-902.")

    # 4) L6-903 Web Pixel audit — commercial templates or when present (15 pts)
    l6_903 = _parse_json_or_dict(fields.get("L6-903"))
    l6_903_required = (content_type in COMMERCIAL_CONTENT_TYPES) or (l6_903 is not None)
    l6_903_status = "NOT_APPLICABLE"
    l6_903_ok = True
    if l6_903_required:
        possible += 15.0
        l6_903_ok = False
        if l6_903 is not None:
            t_stat = str(l6_903.get("telemetry_status") or "").strip().upper()
            var = l6_903.get("tracking_variance_pct", l6_903.get("variance_pct"))
            if t_stat in HONEST_PIXEL_PRE_PUBLISH_STATUSES:
                l6_903_ok = True
                l6_903_status = t_stat
                honest_pre_publish_nodes.append("L6-903")
            elif isinstance(var, (int, float)):
                l6_903_ok = float(var) < 2.0
                l6_903_status = "REAL_PIXEL_PASS" if l6_903_ok else f"REAL_PIXEL_FAIL(variance={var}%)"
            else:
                l6_903_status = "INVALID_PAYLOAD"
        else:
            l6_903_status = "MISSING"
        if l6_903_ok:
            earned += 15.0
        else:
            failed_nodes.append({"field_id": "L6-903", "reason": f"Web Pixel audit status={l6_903_status}"})
            recs.append("Emit honest PRE_PUBLISH_AWAITING_STORE_EVENTS or real Web Pixel variance < 2.0% on L6-903.")

    # 5) L6-501 editorial & factual quality report (10 pts)
    possible += 10.0
    l6_501 = _parse_json_or_dict(fields.get("L6-501"))
    l6_501_txt = _to_text(fields.get("L6-501"))
    l6_501_verdict = (
        str(
            (l6_501 or {}).get("audit_verdict")
            or (l6_501 or {}).get("overall_verdict")
            or (l6_501 or {}).get("verdict")
            or (l6_501 or {}).get("status")
            or ""
        )
        .strip()
        .upper()
        if isinstance(l6_501, dict)
        else ""
    )
    l6_501_failed_items: list[str] = []
    if isinstance(l6_501, dict) and isinstance(l6_501.get("items"), list):
        for it in l6_501["items"]:
            if isinstance(it, dict):
                ist = str(it.get("status") or it.get("verdict") or "").strip().upper()
                if ist in ("FAIL", "HARD_FAIL", "BLOCKED", "REJECTED"):
                    l6_501_failed_items.append(str(it.get("id") or it.get("area") or ist))
    l6_501_verdict_failed = (
        l6_501_verdict in ("FAIL", "HARD_FAIL", "BLOCKED", "REJECTED")
        or bool(l6_501_failed_items)
    )
    l6_501_ok = bool(l6_501) and not UNRESOLVED_SLOT_RE.search(l6_501_txt) and not l6_501_verdict_failed
    if l6_501_ok:
        earned += 10.0
    else:
        fail_detail = (
            f"L6-501 audit_verdict={l6_501_verdict or 'FAIL'}"
            + (f" (failed_items={l6_501_failed_items})" if l6_501_failed_items else "")
            if l6_501_verdict_failed
            else "missing or unhydrated editorial_and_factual_quality_report"
        )
        failed_nodes.append(
            {
                "field_id": "L6-501",
                "reason": fail_detail,
            }
        )

    # 6) L6-502 unified_publish_manifest (10 pts)
    possible += 10.0
    l6_502 = _parse_json_or_dict(fields.get("L6-502"))
    l6_502_txt = _to_text(fields.get("L6-502"))
    l6_502_legacy = bool(LEGACY_L5_4XX_RE.search(l6_502_txt) or LEGACY_PAID_TTS_RE.search(l6_502_txt))
    l6_502_ok = bool(l6_502) and not UNRESOLVED_SLOT_RE.search(l6_502_txt) and not l6_502_legacy
    if l6_502_ok:
        earned += 10.0
    else:
        failed_nodes.append({
            "field_id": "L6-502",
            "reason": "legacy L5-4xx/TTS leak in unified_publish_manifest" if l6_502_legacy else "missing or invalid unified_publish_manifest",
        })

    # 7) L6-515 multimodal_asset_production_queue (10 pts)
    possible += 10.0
    l6_515 = _parse_json_or_dict(fields.get("L6-515"))
    l6_515_txt = _to_text(fields.get("L6-515"))
    l6_515_legacy = bool(LEGACY_L5_4XX_RE.search(l6_515_txt) or LEGACY_PAID_TTS_RE.search(l6_515_txt))
    l6_515_ok = bool(l6_515) and not UNRESOLVED_SLOT_RE.search(l6_515_txt) and not l6_515_legacy
    if l6_515_ok:
        earned += 10.0
    else:
        failed_nodes.append({
            "field_id": "L6-515",
            "reason": "legacy L5-4xx/TTS leak in multimodal_asset_production_queue" if l6_515_legacy else "missing or invalid multimodal_asset_production_queue",
        })

    # Optional telemetry consistency check on L4-909 deterministic rhythm tool
    l4_909 = _parse_json_or_dict(fields.get("L4-909"))
    l4_909_ok = False
    if l4_909 is not None:
        r_v = l4_909.get("single_sentence_section_ratio")
        s_v = l4_909.get("sentence_len_std_words")
        if isinstance(r_v, (int, float)) and isinstance(s_v, (int, float)):
            l4_909_ok = float(r_v) <= 0.20 and float(s_v) >= 4.0

    score = round(_clamp((earned / possible) * 100.0 if possible > 0 else 0.0), 2)
    report = {
        "l6_readiness_score": score,
        "ready": score >= 90.0 and len(failed_nodes) == 0,
        "seo_meta_spine": {
            "L4-301_ok": t_ok,
            "L4-302_ok": d_ok,
            "L4-303_ok": s_ok,
        },
        "l4_909_rhythm_tool_ok": l4_909_ok,
        "l6_901_ssr_parity": {"ok": l6_901_ok, "ssr_token_coverage": l6_901_cov},
        "l6_902_cwv_bundle": {"ok": l6_902_ok, "status": l6_902_status},
        "l6_903_pixel_audit": {"ok": l6_903_ok, "required": l6_903_required, "status": l6_903_status},
        "l6_501_quality_report_ok": l6_501_ok,
        "l6_502_publish_manifest_ok": l6_502_ok,
        "l6_515_media_queue_ok": l6_515_ok,
        "honest_pre_publish_nodes": honest_pre_publish_nodes,
        "failed_l6_nodes": failed_nodes,
    }
    return score, report, recs


def _build_column_repair_targets(
    fields: dict[str, Any],
    scores_map: dict[str, float],
    details_map: dict[str, dict[str, Any]],
    site_dna_report: dict[str, Any],
    l6_report: dict[str, Any] | None = None,
    content_type: str = "landing_page_sales",
    threshold: float = 92.0,
) -> list[dict[str, Any]]:
    """
    Emit concrete per-column repair targets `[{field_id, metric, gap, prescription}]`
    whenever any core dimension or Site-DNA alignment scores < `threshold` (default 92.0).
    """
    is_editorial = content_type in EDITORIAL_TECHNICAL_CONTENT_TYPES
    targets: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    def add_target(field_id: str, metric: str, current_score: float, gap_detail: str, prescription: str) -> None:
        key = (field_id, metric)
        if key in seen_keys:
            return
        seen_keys.add(key)
        score_gap = round(max(0.0, threshold - current_score), 2)
        targets.append({
            "field_id": field_id,
            "metric": metric,
            "current_score": round(current_score, 2),
            "score_gap": score_gap,
            "gap": f"score={current_score:.2f} (<{threshold:.0f}, gap={score_gap:.2f}): {gap_detail}",
            "prescription": prescription,
        })

    # 1) Hook & clarity (< 90)
    s_hook = scores_map["hook_and_clarity_score"]
    if s_hook < threshold:
        d = details_map["hook_and_clarity_score"]
        if is_editorial:
            if not (1 <= d.get("meta_title_chars", 0) <= 60):
                add_target(
                    "L4-301",
                    "hook_and_clarity_score",
                    s_hook,
                    f"meta_title_chars={d.get('meta_title_chars', 0)} (required 1..60)",
                    "Provide a clear, keyword-aligned L4-301 SEO title <= 60 chars.",
                )
            if not (1 <= d.get("meta_description_chars", 0) <= 160):
                add_target(
                    "L4-302",
                    "hook_and_clarity_score",
                    s_hook,
                    f"meta_description_chars={d.get('meta_description_chars', 0)} (required 1..160)",
                    "Provide a concrete L4-302 meta description <= 160 chars stating the core reader takeaway.",
                )
        else:
            if not d.get("hero_present") or len(d.get("hero_signals", [])) < 4 or d.get("throat_clearing_hits"):
                add_target(
                    "L3-904",
                    "hook_and_clarity_score",
                    s_hook,
                    f"hero_present={d.get('hero_present')}, signals={d.get('hero_signals')}, fluff={d.get('throat_clearing_hits')}",
                    "Deliver an instant 3-second confidence hero with concrete outcome, metric/trust proof, actionable CTA, and zero throat-clearing fluff.",
                )
        if (
            not d.get("opening_has_concrete_metric")
            or d.get("lead_sentence_words", 0) == 0
            or d.get("lead_sentence_words", 0) > 22
            or d.get("throat_clearing_hits")
        ):
            add_target(
                "L4-901",
                "hook_and_clarity_score",
                s_hook,
                f"lead_sentence_words={d.get('lead_sentence_words')}, concrete_metric={d.get('opening_has_concrete_metric')}",
                "Open Part 1 with a <=22-word BLUF sentence containing a concrete metric/timeframe and zero throat-clearing openers.",
            )

    # 2) Explanation depth (< 90)
    s_depth = scores_map["explanation_depth_score"]
    if s_depth < threshold:
        d = details_map["explanation_depth_score"]
        dens = d.get("density_per_500_words", {})
        if dens.get("numbers_with_units", 0.0) < 2.5:
            add_target(
                "L4-904",
                "explanation_depth_score",
                s_depth,
                f"numbers_with_units={dens.get('numbers_with_units', 0.0)}/500w (target >= 2.5)",
                "Inject verifiable numbers, units, pricing/ROI ranges, and benchmark metrics (>=2.5 per 500 words) into Part 4 proof.",
            )
        if dens.get("examples", 0.0) < 1.8 or dens.get("analogies", 0.0) < 0.5:
            add_target(
                "L4-902",
                "explanation_depth_score",
                s_depth,
                f"examples={dens.get('examples', 0.0)}/500w, analogies={dens.get('analogies', 0.0)}/500w",
                "Add worked examples, concrete failure/success scenarios, and practitioner analogies/rules of thumb in Part 2 deep dive.",
            )
        if dens.get("tradeoffs", 0.0) < 1.2:
            add_target(
                "L4-905",
                "explanation_depth_score",
                s_depth,
                f"tradeoffs={dens.get('tradeoffs', 0.0)}/500w (target >= 1.2)",
                "Add explicit engineering/commercial trade-offs, break-even comparisons, and 'when NOT to choose' criteria in Part 5.",
            )
        if not any(t["metric"] == "explanation_depth_score" for t in targets):
            add_target(
                "L4-902",
                "explanation_depth_score",
                s_depth,
                f"total_words={d.get('total_words', 0)} insufficient non-commodity proof density",
                "Expand Parts 01-05 with concrete metrics, worked examples, trade-offs, and analogies.",
            )

    # 3) Persuasion & CRO (< 90) — archetype-aware
    s_cro = scores_map["persuasion_and_cro_score"]
    if s_cro < threshold:
        d = details_map["persuasion_and_cro_score"]
        if is_editorial:
            if d.get("internal_link_items_count", 0) < 5 or d.get("rich_internal_link_items", 0) < 3:
                add_target(
                    "L3-903",
                    "persuasion_and_cro_score",
                    s_cro,
                    f"internal_link_items={d.get('internal_link_items_count', 0)}, rich_links={d.get('rich_internal_link_items', 0)}",
                    "Populate >=5 contextual internal link bridges in L3-903 with source_part, anchor_text, href, and intent_bridge.",
                )
            if d.get("l4_904_proof_metrics_count", 0) < 4 or len(d.get("l4_904_authority_cues", [])) < 4:
                add_target(
                    "L4-904",
                    "persuasion_and_cro_score",
                    s_cro,
                    f"proof_metrics={d.get('l4_904_proof_metrics_count', 0)}, authority_cues={len(d.get('l4_904_authority_cues', []))}",
                    "Strengthen L4-904 technical/editorial authority with >=4 concrete benchmarks, metrics, and worked case studies.",
                )
            if len(d.get("l4_906_next_step_cues", [])) < 4 or d.get("vague_cta_hits", 0) > 0:
                add_target(
                    "L4-906",
                    "persuasion_and_cro_score",
                    s_cro,
                    f"next_step_cues={len(d.get('l4_906_next_step_cues', []))}, vague_cta_hits={d.get('vague_cta_hits', 0)}",
                    "Close L4-906 with a concrete implementation checklist, evaluation scorecard, and specific next-step directive.",
                )
        else:
            if d.get("microcopy_items_count", 0) < 3:
                add_target(
                    "L4-908",
                    "persuasion_and_cro_score",
                    s_cro,
                    f"microcopy_items_count={d.get('microcopy_items_count', 0)} (target >= 3)",
                    "Populate >=3 concrete objection-snapping microcopy blocks (no hidden fees, written SLA/warranty, turnaround) beside CTAs.",
                )
            if len(d.get("risk_reversal_hits", [])) < 4:
                add_target(
                    "L3-905",
                    "persuasion_and_cro_score",
                    s_cro,
                    f"risk_reversal_hits={len(d.get('risk_reversal_hits', []))} (target >= 4)",
                    "Strengthen risk reversal in L3-905 offer stack (written guarantee/warranty, fixed-price scope, SLA, or cancellation safety).",
                )
            if d.get("specific_cta_count", 0) < 3 or d.get("vague_cta_hits", 0) > 0:
                add_target(
                    "L4-906",
                    "persuasion_and_cro_score",
                    s_cro,
                    f"specific_cta_count={d.get('specific_cta_count', 0)}, vague_cta_hits={d.get('vague_cta_hits', 0)}",
                    "Replace vague CTAs with specific action-verb + deliverable/timeframe CTAs and benefit-before-feature framing in Part 6.",
                )

    # 4) Human rhythm (< 90)
    s_rhythm = scores_map["human_rhythm_score"]
    if s_rhythm < threshold:
        d = details_map["human_rhythm_score"]
        rhythm_issues: list[str] = []
        if d.get("sentence_len_std_words", 0.0) < 6.0:
            rhythm_issues.append(f"std_dev={d.get('sentence_len_std_words', 0.0)} (<6.0)")
        if d.get("single_sentence_section_ratio", 1.0) > 0.10:
            rhythm_issues.append(f"single_sentence_ratio={d.get('single_sentence_section_ratio')} (>0.10)")
        if d.get("core_ai_slop_hits") or d.get("extended_ai_slop_hits"):
            rhythm_issues.append(f"ai_slop={d.get('core_ai_slop_hits', []) + d.get('extended_ai_slop_hits', [])}")
        if d.get("passive_sentence_ratio", 0.0) > 0.15:
            rhythm_issues.append(f"passive_ratio={d.get('passive_sentence_ratio')}")
        add_target(
            "L4-909",
            "human_rhythm_score",
            s_rhythm,
            "; ".join(rhythm_issues) or "human prose rhythm below 90",
            "Vary sentence lengths (std_dev >= 6 words), merge single-sentence sections (ratio <= 0.10), eliminate AI-slop clichés, and prefer active voice across L4-901..L4-906.",
        )
        for pid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
            pval = fields.get(pid)
            if isinstance(pval, str) and pval.strip():
                p_lower = pval.lower()
                hits = [t for t in CORE_AI_SLOP_PHRASES if t in p_lower]
                p_stats = _compute_rhythm_stats(pval)
                if hits or p_stats["sentence_len_std_words"] < 4.0 or p_stats["single_sentence_section_ratio"] > 0.20:
                    add_target(
                        pid,
                        "human_rhythm_score",
                        s_rhythm,
                        f"slop={hits}, std_dev={p_stats['sentence_len_std_words']}, chunk_ratio={p_stats['single_sentence_section_ratio']}",
                        f"Rewrite {pid} removing AI-slop clichés and enforcing varied multi-sentence paragraphs (std_dev >= 4, chunk_ratio <= 0.20).",
                    )

    # 5) FAQ grounding (< 90)
    s_faq = scores_map["faq_grounding_score"]
    if s_faq < threshold:
        d = details_map["faq_grounding_score"]
        raw_ref = d.get("parts_referenced", [])
        raw_avail = d.get("parts_available", [])
        ref_cnt = len(raw_ref) if isinstance(raw_ref, (list, tuple, set)) else int(raw_ref or 0)
        avail_cnt = len(raw_avail) if isinstance(raw_avail, (list, tuple, set)) else int(raw_avail or 0)
        add_target(
            "L4-907",
            "faq_grounding_score",
            s_faq,
            f"faq_count={d.get('faq_count', 0)}, parts_referenced={ref_cnt}/{avail_cnt}, filler={d.get('filler_hits', [])}",
            "Author 10-15 substantive Q&A items in L4-907 explicitly grounded in Parts 01-06 concepts/metrics with zero generic filler.",
        )

    # 6) Media & voice cohesion (< 90) + Fish Audio TTS hygiene
    s_media = scores_map["media_and_voice_cohesion_score"]
    d_media_det = details_map["media_and_voice_cohesion_score"]
    fish_tts = d_media_det.get("fish_audio_tts_profile") or {}
    if fish_tts.get("legacy_paid_tts_detected"):
        add_target(
            "L5-911",
            "media_and_voice_cohesion_score",
            s_media,
            "legacy paid TTS vendor string detected in L5-910..L5-912",
            "Bind L5-910..L5-912 strictly to Fish Audio tts_tier profiles (s2.1-pro / drama-3) with valid reference_id and prosody parameters.",
        )
    if s_media < threshold:
        d = d_media_det
        if d.get("below_500x500_violations") or d.get("image_dimensions_checked", 0) == 0:
            add_target(
                "L5-902",
                "media_and_voice_cohesion_score",
                s_media,
                f"dimensions_checked={d.get('image_dimensions_checked', 0)}, violations={d.get('below_500x500_violations', [])[:4]}",
                "Enforce >= 1024x1024 (>= 500x500px floor) image dimensions and explicit negative prompts across L5-901..L5-906 and L4-911.",
            )
        if (
            (not d.get("voiceover_has_speak_tag") and d.get("voiceover_fish_audio_inline_tags", 0) == 0)
            or d.get("voiceover_break_markers", 0) < 2
            or not d.get("voiceover_has_pacing_cues")
        ):
            add_target(
                "L5-910",
                "media_and_voice_cohesion_score",
                s_media,
                f"speak_tag={d.get('voiceover_has_speak_tag')}, breaks={d.get('voiceover_break_markers', 0)}, fish_tags={d.get('voiceover_fish_audio_inline_tags', 0)}, pacing={d.get('voiceover_has_pacing_cues')}",
                "Wrap L5-910 voiceover in <speak>...</speak> with >=2 SSML <break>/[pause] or Fish Audio inline prosody/pause tags, WPM/tone/LUFS cues, and body-copy alignment.",
            )
        if not any(t["metric"] == "media_and_voice_cohesion_score" for t in targets):
            add_target(
                "L5-901",
                "media_and_voice_cohesion_score",
                s_media,
                f"negative_prompt_coverage={d.get('negative_prompt_coverage')}, cross_modal={d.get('cross_modal_aligned_fields')}",
                "Align L5-901..L5-914 media/video/voice specs with body copy entities and ensure negative constraints on all visual columns.",
            )

    # 7) Site-DNA & dynamic skeleton alignment (< 90 or drift/unresolved slots)
    s_dna = float(site_dna_report.get("site_dna_alignment_score", 0.0))
    if s_dna < threshold or site_dna_report.get("off_subject_drift_detected") or site_dna_report.get("unresolved_skeleton_slots"):
        for flag in site_dna_report.get("off_subject_drift_flags", []):
            for fid in flag.get("drifted_fields", []):
                add_target(
                    fid,
                    "site_dna_alignment_score",
                    s_dna,
                    f"off-subject drift in {flag['group']} (missing anchors={flag.get('missing_anchors', [])[:5]})",
                    f"Re-hydrate {fid} using L1-000 (excel_base_brief), L1-903 (overall_site_description), and L1-905 (dynamic_site_dna_and_prompt_adapter) entities/topics.",
                )
        for slot_err in site_dna_report.get("unresolved_skeleton_slots", []):
            add_target(
                slot_err["field_id"],
                "site_dna_alignment_score",
                s_dna,
                f"unresolved skeleton slots: {slot_err['slots'][:5]}",
                f"Resolve all {{{{...}}}} / :pending placeholders in {slot_err['field_id']} via left-to-right row hydration before validation.",
            )
        json_ld_cov = site_dna_report.get("group_coverage", {}).get("json_ld_l4_910", {})
        if json_ld_cov.get("retired_schema_detected"):
            add_target(
                "L4-910",
                "site_dna_alignment_score",
                s_dna,
                "retired FAQPage/HowTo schema detected in L4-910",
                "Remove retired FAQPage and HowTo @type entries from L4-910 JSON-LD @graph.",
            )

    # 8) L6 deterministic tool & publish readiness (< 90 when L6 fields are present)
    if isinstance(l6_report, dict):
        s_l6 = float(l6_report.get("l6_readiness_score", 100.0))
        has_any_l6 = any(fid in fields for fid in V3_L6_AUDIT_IDS)
        if has_any_l6 and s_l6 < threshold:
            for fail in l6_report.get("failed_l6_nodes", []):
                fid = str(fail.get("field_id") or "L6-502")
                reason = str(fail.get("reason") or "L6 readiness check failed")
                add_target(
                    fid,
                    "l6_readiness_score",
                    s_l6,
                    reason,
                    f"Fix deterministic/audit check on {fid} ({reason}) without fabricating pre-publish telemetry.",
                )

    return targets


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _detect_deferred_media(result_dict: dict[str, Any], fields: dict[str, Any]) -> bool:
    """Detect whether media generation has been deferred to a later stage.

    Returns True when any of these conditions hold:
      - result_dict["media_status"] == "DEFERRED_TO_LATER_STAGE"
      - result_dict["defer_media"] is True
      - No L5-* fields are present in the fields map at all
    """
    media_status = str(result_dict.get("media_status") or "").strip().upper()
    if media_status == "DEFERRED_TO_LATER_STAGE":
        return True
    defer_flag = result_dict.get("defer_media")
    if defer_flag is True:
        return True
    # Check if any L5-* field exists with non-empty content
    for fid in V3_L5_MEDIA_IDS:
        val = fields.get(fid)
        if val is not None and _to_text(val).strip():
            return False
    return True


def _build_effective_weights(media_deferred: bool) -> dict[str, float]:
    """Return dimension weights, redistributing L5 weight proportionally when media is deferred.

    When media_deferred is True, the L5 (media_and_voice_cohesion_score) weight of 0.14
    is redistributed proportionally across the remaining 5 active dimensions so that
    the total still sums to 1.0. Default full-pipeline weights remain untouched.
    """
    if not media_deferred:
        return dict(DIMENSION_WEIGHTS)

    l5_key = "media_and_voice_cohesion_score"
    l5_weight = DIMENSION_WEIGHTS[l5_key]  # 0.14
    active_keys = [k for k in DIMENSION_WEIGHTS if k != l5_key]
    active_total = sum(DIMENSION_WEIGHTS[k] for k in active_keys)  # 0.86

    effective: dict[str, float] = {}
    for k in active_keys:
        # Redistribute L5 weight proportionally to each active dimension's share
        effective[k] = DIMENSION_WEIGHTS[k] + (l5_weight * DIMENSION_WEIGHTS[k] / active_total)
    effective[l5_key] = 0.0  # Zero out L5 when deferred
    return effective


def score_pipeline_output(result_dict: dict[str, Any]) -> dict[str, Any]:
    """
    Evaluate an Enterprise Waterfall v3.0 (60-column spine) pipeline output across
    6 masterpiece dimensions plus Site-DNA alignment, Fish Audio TTS compliance,
    honest pre-publish L6 deterministic publish readiness, and per-column repair targets.
    Returns a 0-100 composite score, tier classification, per-dimension breakdown,
    diagnostics, column_repair_targets, and improvement_actions.

    Deferred-media mode: when media_status == "DEFERRED_TO_LATER_STAGE" or
    defer_media=True or no L5-* fields are present, the L5 dimension weight is
    redistributed proportionally across the 5 active content/SEO/GEO/conversion
    dimensions and the result includes "media_deferred": True and
    "scoring_mode": "content_first_deferred_media".
    """
    fields = _extract_fields_map(result_dict)
    keyword = str(result_dict.get("keyword") or fields.get("L1-001") or "")
    location = str(result_dict.get("location") or fields.get("L1-002") or "")
    content_type = str(result_dict.get("content_type") or fields.get("L1-901") or "landing_page_sales")

    # Detect deferred-media mode before scoring
    media_deferred = _detect_deferred_media(result_dict, fields)
    effective_weights = _build_effective_weights(media_deferred)
    scoring_mode = "content_first_deferred_media" if media_deferred else "full_pipeline"

    s_hook, d_hook, r_hook = _score_hook_and_clarity(fields, keyword, location, content_type)
    s_depth, d_depth, r_depth = _score_explanation_depth(fields)
    s_cro, d_cro, r_cro = _score_persuasion_and_cro(fields, content_type)
    s_rhythm, d_rhythm, r_rhythm = _score_human_rhythm(fields)
    s_faq, d_faq, r_faq = _score_faq_grounding(fields, keyword, location)
    s_media, d_media, r_media = _score_media_and_voice_cohesion(fields, keyword, location, content_type)
    s_dna, site_dna_report, r_dna = _score_site_dna_and_skeleton_alignment(fields, keyword, location)
    s_l6, l6_report, r_l6 = _score_l6_deterministic_and_publish_readiness(fields, content_type)

    # Enforce non-deferred required archetype column coverage (prevent re-normalizing missing or failed/insufficient L4 body/meta to 100.0).
    field_metadata = result_dict.get("field_metadata") if isinstance(result_dict.get("field_metadata"), dict) else {}

    def _is_unsatisfied_prose_part(fid: str) -> bool:
        raw_text = _to_text(fields.get(fid)).strip()
        if not raw_text:
            return True
        upper = raw_text.upper()
        if upper.startswith("INSUFFICIENT_EVIDENCE") or upper.startswith("INSUFFICIENT_DATA"):
            return True
        if len(raw_text.split()) < 100:
            return True
        meta = field_metadata.get(fid)
        if isinstance(meta, dict):
            val_info = meta.get("validation")
            if isinstance(val_info, dict) and val_info.get("passed") is False:
                for err in (val_info.get("errors") or []):
                    if isinstance(err, dict):
                        rid = str(err.get("canonical_rule_id") or err.get("rule_id") or "")
                        if rid in ("VAL_LONGFORM_PART_MIN", "EVIDENCE_GATE"):
                            return True
        return False

    missing_prose_parts = [fid for fid in V3_PROSE_PART_IDS if _is_unsatisfied_prose_part(fid)]
    missing_seo_meta = [fid for fid in V3_SEO_META_IDS if not _to_text(fields.get(fid)).strip()]
    missing_required_l4 = missing_seo_meta + missing_prose_parts
    if missing_prose_parts:
        prose_ratio = (len(V3_PROSE_PART_IDS) - len(missing_prose_parts)) / len(V3_PROSE_PART_IDS)
        s_depth = round(s_depth * prose_ratio, 2)
        s_rhythm = round(s_rhythm * prose_ratio, 2)
        r_depth.append(f"Missing required L4 prose body parts: {missing_prose_parts} (scored proportionally; 0.0 when absent).")
        r_rhythm.append(f"Missing required L4 prose body parts: {missing_prose_parts} (rhythm penalized proportionally).")
    if missing_seo_meta:
        meta_ratio = (len(V3_SEO_META_IDS) - len(missing_seo_meta)) / len(V3_SEO_META_IDS)
        s_hook = round(s_hook * meta_ratio, 2)
        r_hook.append(f"Missing required L4 SEO meta fields: {missing_seo_meta} (hook/clarity penalized proportionally).")

    scores_map = {
        "hook_and_clarity_score": s_hook,
        "explanation_depth_score": s_depth,
        "persuasion_and_cro_score": s_cro,
        "human_rhythm_score": s_rhythm,
        "faq_grounding_score": s_faq,
        "media_and_voice_cohesion_score": s_media,
    }
    details_map = {
        "hook_and_clarity_score": d_hook,
        "explanation_depth_score": d_depth,
        "persuasion_and_cro_score": d_cro,
        "human_rhythm_score": d_rhythm,
        "faq_grounding_score": d_faq,
        "media_and_voice_cohesion_score": d_media,
    }

    # Use effective weights (redistributed when deferred, default otherwise)
    composite = round(
        _clamp(sum(scores_map[k] * effective_weights[k] for k in DIMENSION_WEIGHTS)),
        2,
    )
    l6_501_failed = not bool(l6_report.get("l6_501_quality_report_ok", True)) and any(
        isinstance(fn, dict) and fn.get("field_id") == "L6-501" and "audit_verdict=" in str(fn.get("reason") or "")
        for fn in (l6_report.get("failed_l6_nodes") or [])
    )
    l6_502_raw = fields.get("L6-502")
    l6_502_blocked = (
        isinstance(l6_502_raw, dict)
        and str(l6_502_raw.get("publish_status") or "").strip().upper() == "BLOCKED"
    )
    gate_failures: list[str] = []
    for _mfid, _mval in field_metadata.items():
        if not isinstance(_mval, dict):
            continue
        _mv = _mval.get("validation")
        if isinstance(_mv, dict) and _mv.get("passed") is False:
            for _err in (_mv.get("errors") or []):
                if isinstance(_err, dict):
                    _rid = str(_err.get("canonical_rule_id") or _err.get("rule_id") or "")
                    if _rid in ("RESEARCH_BRIEF_GATE", "EVIDENCE_GATE"):
                        gate_failures.append(f"{_mfid}:{_rid}")
    if missing_required_l4 or l6_501_failed or l6_502_blocked or gate_failures:
        composite = min(composite, 69.9)
        tier = "BELOW_BAR"
    elif composite >= 92.0:
        tier = "MASTERPIECE"
    elif composite >= 82.0:
        tier = "PUBLICATION_READY"
    elif composite >= 70.0:
        tier = "NEEDS_POLISH"
    else:
        tier = "BELOW_BAR"

    column_repair_targets = _build_column_repair_targets(
        fields,
        scores_map,
        details_map,
        site_dna_report,
        l6_report=l6_report,
        content_type=content_type,
        threshold=92.0,
    )

    recommendations = r_hook + r_depth + r_cro + r_rhythm + r_faq + r_media
    improvement_actions = list(recommendations)
    for r in r_dna + r_l6:
        if r not in improvement_actions:
            improvement_actions.append(r)

    v3_spine_coverage = {
        "l4_seo_meta_present": sum(1 for fid in V3_SEO_META_IDS if fid in fields and _to_text(fields[fid]).strip()),
        "l4_prose_parts_present": sum(1 for fid in V3_PROSE_PART_IDS if fid in fields and _to_text(fields[fid]).strip()),
        "l4_extended_present": sum(1 for fid in V3_L4_EXTENDED_IDS if fid in fields and _to_text(fields[fid]).strip()),
        "l5_media_present": sum(1 for fid in V3_L5_MEDIA_IDS if fid in fields and _to_text(fields[fid]).strip()),
        "l6_audit_present": sum(1 for fid in V3_L6_AUDIT_IDS if fid in fields and _to_text(fields[fid]).strip()),
    }

    return {
        "scorer_version": SCORER_VERSION,
        "composite_score": composite,
        "tier": tier,
        "missing_required_fields": missing_required_l4,
        "media_deferred": media_deferred,
        "scoring_mode": scoring_mode,
        "scores": scores_map,
        "sub_scores": {
            **scores_map,
            "site_dna_alignment_score": s_dna,
            "l6_readiness_score": s_l6,
        },
        "dimensions": {
            k: {
                "score": scores_map[k],
                "weight": effective_weights[k],
                "weighted_contribution": round(scores_map[k] * effective_weights[k], 2),
                "details": details_map[k],
            }
            for k in DIMENSION_WEIGHTS
        },
        "diagnostics": {
            **details_map,
            "site_dna_and_skeleton_alignment": site_dna_report,
            "site_dna_alignment_score": s_dna,
            "l6_deterministic_and_publish_readiness": l6_report,
            "l6_readiness_score": s_l6,
            "v3_spine_coverage": v3_spine_coverage,
            "column_repair_targets": column_repair_targets,
        },
        "column_repair_targets": column_repair_targets,
        "fields_evaluated": len(fields),
        "recommendations": recommendations,
        "improvement_actions": improvement_actions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Masterpiece Marketing & Explanation Scorer for Enterprise Waterfall v3.0"
    )
    parser.add_argument(
        "--input-json",
        required=True,
        help="Path to pipeline output JSON (or checkpoint state JSON) to score.",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="Optional minimum composite score threshold (exits 1 if below).",
    )
    args = parser.parse_args(argv)

    in_path = Path(args.input_json)
    payload = json.loads(in_path.read_text(encoding="utf-8"))
    report = score_pipeline_output(payload)
    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.min_score is not None and report["composite_score"] < args.min_score:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
