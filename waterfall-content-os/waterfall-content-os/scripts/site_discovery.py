#!/usr/bin/env python3
"""Autonomous per-site discovery and first-party evidence normalization.

Stdlib-only, deterministic module that:
  1. Normalizes arbitrary first-party evidence shapes (lists, dicts, wrappers,
     JSON strings, plain strings) into canonical 3-key items plus rich metadata.
  2. Classifies site types from profile/state/brief signals with transparent
     scores and confidence.
  3. Produces site-type-specific discovery question plans and metadata-only
     prompt blocks that never leak raw evidence statements or sources.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

SCHEMA_VERSION = "site_discovery_v1"

SITE_TYPES: tuple[str, ...] = (
    "local_service",
    "b2b_saas",
    "professional_services",
    "ecommerce",
    "editorial_media",
    "general",
)

EVIDENCE_CATEGORIES: tuple[str, ...] = (
    "credential",
    "measurement",
    "case_study",
    "testimonial",
    "pricing",
    "process",
    "product",
    "shipping",
    "policy",
    "research",
    "team",
    "partner",
    "other",
)

_EVIDENCE_CATEGORIES_SET: frozenset[str] = frozenset(EVIDENCE_CATEGORIES)
_SITE_TYPES_SET: frozenset[str] = frozenset(SITE_TYPES)

_EVIDENCE_TYPE_ALIASES: dict[str, str] = {
    "review": "testimonial",
    "reviews": "testimonial",
    "testimonials": "testimonial",
    "certification": "credential",
    "certifications": "credential",
    "certified": "credential",
    "credentials": "credential",
    "methodology": "process",
    "processes": "process",
    "spec": "product",
    "specs": "product",
    "specification": "product",
    "specifications": "product",
    "author": "team",
    "authors": "team",
    "guarantee": "policy",
    "policies": "policy",
    "study": "research",
    "studies": "research",
    "returns": "shipping",
    "shipping": "shipping",
    "delivery": "shipping",
    "metrics": "measurement",
    "metric": "measurement",
    "measurements": "measurement",
    "case_study": "case_study",
    "case study": "case_study",
    "case studies": "case_study",
}

_WRAPPER_KEYS: frozenset[str] = frozenset(
    {"first_party_evidence", "evidence", "items", "entries", "records"}
)

_STATEMENT_KEYS: tuple[str, ...] = (
    "statement",
    "claim",
    "fact",
    "text",
    "detail",
    "description",
    "summary",
    "content",
)

_TYPE_KEYS: tuple[str, ...] = (
    "type",
    "category",
    "kind",
    "evidence_type",
)

_SOURCE_KEYS: tuple[str, ...] = (
    "source",
    "url",
    "link",
    "citation",
    "report",
    "reference",
    "source_url",
    "source_name",
)

_MEASUREMENT_METRIC_KEYS: frozenset[str] = frozenset(
    {
        "cop",
        "metric",
        "value",
        "rate",
        "percent",
        "sla",
        "time",
        "ms",
        "count",
        "uptime",
        "p99",
        "p95",
        "p50",
        "latency",
        "throughput",
    }
)

_OPTIONAL_L1_KEYS: tuple[str, ...] = (
    "service_data_json",
    "persona_profile",
    "audience_profile",
    "brand_voice",
    "site_base_url",
    "primary_offer",
    "service_category",
    "price_positioning",
    "service_radius",
    "compliance_requirements",
    "review_highlights",
    "seasonality_notes",
    "offer_constraints",
    "competitor_examples",
)

# Ordered case-insensitive classification rules (first match wins).
_RE_CREDENTIAL = re.compile(
    r"\b(?:certified|certifications?|licen[cs]e[ds]?|registered|qualified|"
    r"chartered|accredited|insured|bonded|iso\s*\d+|gas safe|niceic|napit|"
    r"dbs|member of)\b",
    re.IGNORECASE,
)
_RE_PRICING = re.compile(
    r"(?:\b(?:pricing|prices?|costs?|quote|quotations?|fees?|tariffs?|budget|"
    r"per (?:hour|month|day|year))\b|[£$€]\s*\d)",
    re.IGNORECASE,
)
_RE_SHIPPING = re.compile(
    r"\b(?:shipping|delivery|delivered|dispatch|courier|freight|lead time|"
    r"returns?|next-day|same-day|tracking|postage|fulfil(?:ment|led)?)\b",
    re.IGNORECASE,
)
_RE_MEASUREMENT_PCT = re.compile(r"\b\d+(?:\.\d+)?\s*%", re.IGNORECASE)
_RE_MEASUREMENT_UNIT = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:percent|ms|sec(?:s|onds?)?|min(?:s|utes?)?|"
    r"hours?|hrs?|days?|weeks?|months?|years?|yrs?|x|k|gb|mb|tb|kw|kwh|"
    r"cop|sla|p9\d|p50|p95)\b",
    re.IGNORECASE,
)
_RE_MEASUREMENT_DECIMAL = re.compile(r"\b\d+\.\d+\b")
_RE_MEASUREMENT_TERM = re.compile(
    r"\b(?:sla|uptime|measured|benchmark|performance|latency|throughput|results?)\b",
    re.IGNORECASE,
)
_RE_DIGIT = re.compile(r"\d")

_RE_TESTIMONIAL = re.compile(
    r"\b(?:testimonials?|reviews?|rat(?:ed|ing|ings)|stars?|feedback|"
    r"satisfaction|trustpilot|recommend(?:ed|s)?|customer said|client said|"
    r"happy customer|google reviews)\b",
    re.IGNORECASE,
)
_RE_CASE_STUDY = re.compile(
    r"\b(?:case stud(?:y|ies)|client stor(?:y|ies)|success stor(?:y|ies)|"
    r"before and after|project example|portfolio)\b",
    re.IGNORECASE,
)
_RE_RESEARCH = re.compile(
    r"\b(?:researches?|researched|stud(?:y|ies)|survey|white\s?paper|"
    r"report(?:ing|ed|s)?|analys(?:is|ed|es|e)|dataset|statistics|findings)\b",
    re.IGNORECASE,
)
_RE_TEAM = re.compile(
    r"\b(?:team|founders?|directors?|staff|employees?|years of experience|"
    r"biography|about us|our people|specialists?)\b",
    re.IGNORECASE,
)
_RE_PROCESS = re.compile(
    r"\b(?:process(?:es)?|methodology|workflow|steps?|how we work|onboarding|"
    r"inspection|installation|procedure|timeline|turnaround|quality control)\b",
    re.IGNORECASE,
)
_RE_PARTNER = re.compile(
    r"\b(?:partner(?:ships?|s)?|partnered|integration|integrates?|"
    r"sponsor(?:ship)?|alliance|reseller)\b",
    re.IGNORECASE,
)
_RE_PRODUCT = re.compile(
    r"\b(?:products?|warranty|specifications?|specs?|features?|models?|"
    r"range of|equipment|materials?)\b",
    re.IGNORECASE,
)
_RE_POLICY = re.compile(
    r"\b(?:polic(?:y|ies)|terms|conditions|privacy|gdpr|compliance|compliant|"
    r"regulat\w*|code of conduct|cancellation|insurance|refund|guarantee)\b",
    re.IGNORECASE,
)

# Site-type scoring patterns (\b-bounded, case-insensitive).
_SITE_TYPE_PATTERNS: dict[str, re.Pattern[str]] = {
    "local_service": re.compile(
        r"\b(?:local|near me|nearby|plumber|plumbing|electrician|hvac|roofing|"
        r"roofer|heating|boiler|drainage|emergency call[- ]?out|in your area|"
        r"service area|birmingham|london|manchester|leeds|postcode|repair|"
        r"installer|tradesperson|technician|call[- ]?out)\b",
        re.IGNORECASE,
    ),
    "b2b_saas": re.compile(
        r"\b(?:saas|software|platform|api|dashboard|automation|workflow|cloud|"
        r"integration|enterprise|b2b|subscription|analytics|crm|erp|developer|"
        r"onboarding|seats?|per user)\b",
        re.IGNORECASE,
    ),
    "professional_services": re.compile(
        r"\b(?:consulting|consultancy|advisory|solicitor|law firm|accountant|"
        r"accounting|audit|tax|legal|compliance|bookkeeping|strategy|"
        r"management consulting|financial advisor|chartered)\b",
        re.IGNORECASE,
    ),
    "ecommerce": re.compile(
        r"\b(?:shop|store|checkout|cart|add to cart|buy now|in stock|"
        r"free delivery|shipping|returns|order online|products?|catalogue|"
        r"sku|dropship)\b",
        re.IGNORECASE,
    ),
    "editorial_media": re.compile(
        r"\b(?:blog|article|news|magazine|editorial|guide|tutorial|podcast|"
        r"newsletter|journalist|publication|review series|opinion|feature)\b",
        re.IGNORECASE,
    ),
}

_CONTENT_TYPE_HINTS: dict[str, tuple[str, int]] = {
    "main_service_page": ("local_service", 3),
    "landing_page_sales": ("b2b_saas", 2),
    "informational_blog": ("editorial_media", 3),
    "technical_deep_dive": ("b2b_saas", 3),
}

DEFAULT_REQUIRED_CATEGORIES: dict[str, tuple[str, ...]] = {
    "local_service": ("credential", "measurement", "testimonial", "pricing", "process"),
    "b2b_saas": ("measurement", "case_study", "product", "credential", "policy"),
    "professional_services": ("credential", "case_study", "process", "testimonial", "policy"),
    "ecommerce": ("product", "pricing", "shipping", "testimonial", "policy"),
    "editorial_media": ("credential", "research", "team", "case_study", "measurement"),
    "general": ("measurement", "case_study", "credential", "testimonial", "policy"),
}

_QUESTION_BANK_SPECS: dict[str, tuple[tuple[str, str], ...]] = {
    "local_service": (
        (
            "credential",
            "Which active trade registrations, licences, or insurance certificates (with registration numbers) can we verify and cite for your engineers?",
        ),
        (
            "measurement",
            "What verified operational metrics can you supply (e.g. average response time, first-visit fix rate, jobs completed, or efficiency readings)?",
        ),
        (
            "testimonial",
            "Which verified customer reviews or star ratings (including review platform and date) are approved for publication on this page?",
        ),
        (
            "pricing",
            "What transparent call-out fees, fixed-rate bands, or written quote terms can you confirm for customers in your service area?",
        ),
        (
            "process",
            "What are the exact step-by-step stages from initial booking and site inspection through installation, handover, and aftercare?",
        ),
        (
            "policy",
            "What workmanship guarantees, warranty periods, cancellation terms, and regulatory safety standards apply to every job?",
        ),
        (
            "team",
            "Who are the lead technicians or directors overseeing work on-site, and what specific qualifications or years in the trade do they hold?",
        ),
        (
            "case_study",
            "Can you provide a named or anonymised local job example showing the fault or brief, the completed work, and the measured outcome?",
        ),
    ),
    "b2b_saas": (
        (
            "measurement",
            "Which audited platform performance numbers (uptime SLA, p95/p99 latency, throughput, or customer ROI benchmarks) can you back with internal telemetry?",
        ),
        (
            "case_study",
            "Which verified customer deployments (industry, baseline problem, rollout scope, and measured before/after outcome) are cleared for citation?",
        ),
        (
            "product",
            "What exact product capabilities, API limits, supported integrations, and architecture specifications differentiate your platform?",
        ),
        (
            "credential",
            "Which security certifications, independent audits, or accreditations (e.g. SOC 2 Type II, ISO 27001, penetration test summaries) are currently active?",
        ),
        (
            "policy",
            "What data residency, GDPR/compliance commitments, SLA remedies, and sub-processor or cancellation policies govern enterprise agreements?",
        ),
        (
            "testimonial",
            "Which verified buyer quotes or third-party review ratings (with reviewer role and company or platform source) can be quoted verbatim?",
        ),
        (
            "pricing",
            "What published plan tiers, per-seat or usage pricing metrics, contract minimums, and trial terms should buyers expect?",
        ),
        (
            "process",
            "What is your documented implementation, data migration, security review, and customer onboarding timeline from contract signature to go-live?",
        ),
    ),
    "professional_services": (
        (
            "credential",
            "Which chartered statuses, regulatory body memberships, practicing certificates, and professional indemnity credentials apply to your practice?",
        ),
        (
            "case_study",
            "Which verifiable client engagements (sector, mandate, actions taken, and documented outcome) can be shared without breaching confidentiality?",
        ),
        (
            "process",
            "What is your formal engagement methodology from initial scoping and discovery through deliverables, sign-off, and ongoing advisory reviews?",
        ),
        (
            "testimonial",
            "Which attributed client testimonials or independent directory ratings are cleared for publication with source attribution?",
        ),
        (
            "policy",
            "What regulatory compliance obligations, conflict-of-interest checks, confidentiality standards, and engagement terms govern client work?",
        ),
        (
            "pricing",
            "How are engagements structured commercially (fixed-fee packages, retainers, hourly bands, or milestone billing) and what is included in a quote?",
        ),
        (
            "team",
            "Which named partners, directors, or principal specialists lead client engagements, and what verified credentials and career milestones do they hold?",
        ),
        (
            "measurement",
            "What verifiable firm track-record metrics (client retention, audit pass rates, turnaround times, or matter volumes) can be substantiated?",
        ),
    ),
    "ecommerce": (
        (
            "product",
            "What verified product specifications, dimensions, materials, compatibility details, and manufacturer warranties apply to your core catalogue?",
        ),
        (
            "pricing",
            "What confirmed retail prices, bundle discounts, VAT/tax treatments, and price-match rules are currently active on the store?",
        ),
        (
            "shipping",
            "What exact dispatch cut-off times, courier options, delivery lead times, tracking methods, and return shipping terms apply per region?",
        ),
        (
            "testimonial",
            "Which verified-buyer product reviews and aggregate store ratings (including review platform and count) can be cited accurately?",
        ),
        (
            "policy",
            "What refund windows, exchange procedures, damaged-item guarantees, and consumer privacy or payment security policies are published?",
        ),
        (
            "credential",
            "Which authorised dealer certificates, safety compliance marks, sustainability certifications, or trade accreditations validate your catalogue?",
        ),
        (
            "process",
            "What quality-control checks, packaging standards, order fulfilment steps, and post-purchase support procedures does every order follow?",
        ),
        (
            "measurement",
            "What verified store performance metrics (on-time dispatch rate, defect/return rate, or lab test results) can you substantiate from order data?",
        ),
    ),
    "editorial_media": (
        (
            "credential",
            "What editorial standards, industry accreditations, fact-checking credentials, or publisher awards establish authority for this publication?",
        ),
        (
            "research",
            "Which original datasets, surveys, primary-source reports, or lab/field studies underpin the claims and statistics in this piece?",
        ),
        (
            "team",
            "Who are the named authors, editors, and subject-matter reviewers on this article, and what verified biographies and qualifications do they hold?",
        ),
        (
            "case_study",
            "Which first-hand hands-on tests, real-world examples, or documented field evaluations illustrate the topic with verifiable detail?",
        ),
        (
            "measurement",
            "What concrete benchmark numbers, test measurements, sample sizes, and evaluation dates were recorded during testing or reporting?",
        ),
        (
            "testimonial",
            "Which verified reader feedback highlights, expert quotes, or subscriber endorsements (with attribution) are cleared for inclusion?",
        ),
        (
            "process",
            "What is your documented editorial, sourcing, testing, and peer-review methodology for researching and updating published guides?",
        ),
        (
            "policy",
            "What corrections policy, affiliate/sponsorship disclosure rules, independence guidelines, and privacy terms govern your editorial output?",
        ),
    ),
    "general": (
        (
            "measurement",
            "What verified quantitative metrics, benchmarks, or operational outcomes can you provide with their measurement period and source?",
        ),
        (
            "case_study",
            "Which documented real-world project examples or customer outcomes (baseline, action, verified result) can be cited?",
        ),
        (
            "credential",
            "Which active certifications, registrations, industry memberships, or independent accreditations can be verified and named?",
        ),
        (
            "testimonial",
            "Which verified customer reviews, ratings, or attributed endorsements (with source platform or date) are approved for use?",
        ),
        (
            "policy",
            "What published guarantees, compliance commitments, refund or cancellation terms, and privacy policies apply to customers?",
        ),
        (
            "pricing",
            "What confirmed pricing ranges, fee structures, or quotation terms can be stated accurately without guesswork?",
        ),
        (
            "process",
            "What step-by-step delivery, onboarding, or quality-assurance stages do customers experience from enquiry to completion?",
        ),
        (
            "product",
            "What concrete product or service specifications, deliverables, warranties, and included features define your primary offer?",
        ),
    ),
}


def normalize_evidence_type(raw: Any) -> str:
    """Normalize an evidence type label to a canonical lowercase category when aliased."""
    if not isinstance(raw, str):
        return ""
    cleaned = raw.strip().lower()
    if not cleaned:
        return ""
    return _EVIDENCE_TYPE_ALIASES.get(cleaned, cleaned)


def classify_evidence_text(text: Any) -> str:
    """Classify an evidence statement into a canonical EVIDENCE_CATEGORIES value."""
    if not isinstance(text, str):
        return "other"
    cleaned = text.strip()
    if not cleaned:
        return "other"

    if _RE_CREDENTIAL.search(cleaned):
        return "credential"
    if _RE_PRICING.search(cleaned):
        return "pricing"
    if _RE_SHIPPING.search(cleaned):
        return "shipping"
    if (
        _RE_MEASUREMENT_PCT.search(cleaned)
        or _RE_MEASUREMENT_UNIT.search(cleaned)
        or _RE_MEASUREMENT_DECIMAL.search(cleaned)
        or (_RE_MEASUREMENT_TERM.search(cleaned) and _RE_DIGIT.search(cleaned))
    ):
        return "measurement"
    if _RE_TESTIMONIAL.search(cleaned):
        return "testimonial"
    if _RE_CASE_STUDY.search(cleaned):
        return "case_study"
    if _RE_RESEARCH.search(cleaned):
        return "research"
    if _RE_TEAM.search(cleaned):
        return "team"
    if _RE_PROCESS.search(cleaned):
        return "process"
    if _RE_PARTNER.search(cleaned):
        return "partner"
    if _RE_PRODUCT.search(cleaned):
        return "product"
    if _RE_POLICY.search(cleaned):
        return "policy"
    return "other"


def _normalize_required_categories(required_categories: Any) -> list[str]:
    if required_categories is None:
        return []
    if isinstance(required_categories, str):
        raw_seq: list[Any] = [required_categories]
    elif isinstance(required_categories, (list, tuple, set)):
        raw_seq = list(required_categories)
    else:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw_seq:
        if not isinstance(item, str):
            continue
        cleaned = item.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


def _is_empty_value(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return not val.strip()
    if isinstance(val, (list, tuple, dict, set)):
        return len(val) == 0
    return False


def _lookup_ci_str(mapping: dict[str, Any], keys: tuple[str, ...]) -> str:
    lowered: dict[str, Any] = {}
    for k, v in mapping.items():
        if isinstance(k, str):
            lk = k.strip().lower()
            if lk not in lowered:
                lowered[lk] = v
    for key in keys:
        val = lowered.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_dict_item(d: dict[str, Any]) -> dict[str, str] | None:
    if not d:
        return None
    statement = _lookup_ci_str(d, _STATEMENT_KEYS)
    explicit_type = _lookup_ci_str(d, _TYPE_KEYS)
    source = _lookup_ci_str(d, _SOURCE_KEYS)

    if statement:
        item_type = explicit_type if explicit_type else classify_evidence_text(statement)
        return {"type": item_type, "statement": statement, "source": source}

    # Statementless non-empty dict -> deterministic sorted key: val serialization
    pairs: list[str] = []
    has_numeric_scalar = False
    has_metric_key = False
    for k in sorted(d.keys(), key=lambda x: str(x)):
        v = d[k]
        if _is_empty_value(v):
            continue
        k_str = str(k).strip()
        if k_str.lower() in _MEASUREMENT_METRIC_KEYS:
            has_metric_key = True
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            has_numeric_scalar = True
        if isinstance(v, (dict, list, tuple)):
            val_str = json.dumps(v, sort_keys=True, ensure_ascii=False)
        elif isinstance(v, str):
            val_str = v.strip()
        else:
            val_str = str(v)
        if val_str:
            pairs.append(f"{k_str}: {val_str}")

    if not pairs:
        return None

    serialized = "; ".join(pairs)
    if explicit_type:
        item_type = explicit_type
    elif has_numeric_scalar or has_metric_key:
        item_type = "measurement"
    else:
        item_type = classify_evidence_text(serialized)

    return {"type": item_type, "statement": serialized, "source": source}


def _unwrap_single_key_wrapper(d: dict[str, Any]) -> tuple[bool, Any]:
    if len(d) != 1:
        return False, None
    only_key = next(iter(d))
    if isinstance(only_key, str) and only_key.strip().lower() in _WRAPPER_KEYS:
        return True, d[only_key]
    return False, None


def _collect_items_from_value(
    val: Any,
    out_items: list[dict[str, str]],
    warnings: list[str],
    depth: int = 0,
) -> None:
    if depth > 8 or _is_empty_value(val):
        return

    if isinstance(val, dict):
        is_wrapper, inner = _unwrap_single_key_wrapper(val)
        if is_wrapper:
            _collect_items_from_value(inner, out_items, warnings, depth + 1)
            return
        if "canonical_items" in val and isinstance(val["canonical_items"], list):
            _collect_items_from_value(val["canonical_items"], out_items, warnings, depth + 1)
            return
        extracted = _extract_dict_item(val)
        if extracted is not None:
            out_items.append(extracted)
        return

    if isinstance(val, (list, tuple)):
        for elem in val:
            if _is_empty_value(elem):
                continue
            if isinstance(elem, (list, tuple)):
                _collect_items_from_value(elem, out_items, warnings, depth + 1)
            elif isinstance(elem, dict):
                _collect_items_from_value(elem, out_items, warnings, depth + 1)
            elif isinstance(elem, str):
                s = elem.strip()
                if not s:
                    continue
                if s.startswith("{") or s.startswith("["):
                    try:
                        parsed = json.loads(s)
                    except ValueError:
                        warnings.append("malformed_json_string")
                        continue
                    _collect_items_from_value(parsed, out_items, warnings, depth + 1)
                else:
                    out_items.append(
                        {
                            "type": classify_evidence_text(s),
                            "statement": s,
                            "source": "",
                        }
                    )
            elif isinstance(elem, (int, float, bool)):
                s = str(elem).strip()
                if s:
                    out_items.append(
                        {
                            "type": classify_evidence_text(s),
                            "statement": s,
                            "source": "",
                        }
                    )
        return

    if isinstance(val, str):
        s = val.strip()
        if not s:
            return
        if s.startswith("{") or s.startswith("["):
            try:
                parsed = json.loads(s)
            except ValueError:
                warnings.append("malformed_json_string")
                return
            _collect_items_from_value(parsed, out_items, warnings, depth + 1)
        else:
            out_items.append(
                {
                    "type": classify_evidence_text(s),
                    "statement": s,
                    "source": "",
                }
            )
        return

    if isinstance(val, (int, float, bool)):
        s = str(val).strip()
        if s:
            out_items.append(
                {
                    "type": classify_evidence_text(s),
                    "statement": s,
                    "source": "",
                }
            )


def _compute_fingerprint(item_type: str, statement: str, source: str) -> str:
    payload = json.dumps(
        [item_type, statement, source],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _build_evidence_result(
    input_kind: str,
    extracted: list[dict[str, str]],
    req_cats: list[str],
    warnings: list[str],
    error: str = "",
) -> dict[str, Any]:
    raw_count = len(extracted)
    seen_keys: set[tuple[str, str, str]] = set()
    canonical_items: list[dict[str, str]] = []
    rich_items: list[dict[str, str]] = []
    sources_set: set[str] = set()
    categories_set: set[str] = set()

    for raw_item in extracted:
        t = raw_item["type"].strip()
        st = raw_item["statement"].strip()
        src = raw_item["source"].strip()
        if not st:
            continue
        dedupe_key = (t.lower(), st, src)
        if dedupe_key in seen_keys:
            continue
        seen_keys.add(dedupe_key)

        canonical_items.append({"type": t, "statement": st, "source": src})

        cat = classify_evidence_text(st)
        if cat == "other":
            norm_t = normalize_evidence_type(t)
            if norm_t in _EVIDENCE_CATEGORIES_SET:
                cat = norm_t
        fp = _compute_fingerprint(t, st, src)
        rich_items.append(
            {
                "type": t,
                "statement": st,
                "source": src,
                "category": cat,
                "fingerprint": fp,
            }
        )
        if src:
            sources_set.add(src)
        categories_set.add(cat)

    canonical_count = len(canonical_items)
    has_evidence = canonical_count > 0
    sources_present = sorted(sources_set)
    supplied_categories = sorted(categories_set)
    missing_categories = [c for c in req_cats if c not in categories_set]

    if req_cats:
        coverage_ratio = round((len(req_cats) - len(missing_categories)) / len(req_cats), 2)
    else:
        coverage_ratio = 1.0 if has_evidence else 0.0

    is_sufficient = bool(has_evidence and (not req_cats or not missing_categories))
    parse_warning = "; ".join(sorted(set(warnings)))

    return {
        "schema_version": SCHEMA_VERSION,
        "input_kind": input_kind,
        "canonical_items": canonical_items,
        "rich_items": rich_items,
        "raw_count": raw_count,
        "canonical_count": canonical_count,
        "has_evidence": has_evidence,
        "sources_present": sources_present,
        "supplied_categories": supplied_categories,
        "missing_categories": missing_categories,
        "required_categories": req_cats,
        "coverage_ratio": coverage_ratio,
        "is_sufficient_for_claims": is_sufficient,
        "parse_warning": parse_warning,
        "error": error,
    }


def _normalize_evidence_inner(
    raw: Any,
    req_cats: list[str],
    depth: int = 0,
) -> dict[str, Any]:
    warnings: list[str] = []

    if raw is None:
        return _build_evidence_result("none", [], req_cats, warnings)

    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return _build_evidence_result("none", [], req_cats, warnings)
        if s.startswith("{") or s.startswith("["):
            try:
                parsed = json.loads(s)
            except ValueError:
                warnings.append("malformed_json_string")
                return _build_evidence_result("json_str", [], req_cats, warnings)
            extracted: list[dict[str, str]] = []
            _collect_items_from_value(parsed, extracted, warnings, depth + 1)
            return _build_evidence_result("json_str", extracted, req_cats, warnings)
        extracted = [
            {
                "type": classify_evidence_text(s),
                "statement": s,
                "source": "",
            }
        ]
        return _build_evidence_result("str", extracted, req_cats, warnings)

    if isinstance(raw, (list, tuple)):
        if len(raw) == 0:
            return _build_evidence_result("none", [], req_cats, warnings)
        extracted = []
        _collect_items_from_value(raw, extracted, warnings, depth)
        return _build_evidence_result("list", extracted, req_cats, warnings)

    if isinstance(raw, dict):
        if len(raw) == 0:
            return _build_evidence_result("none", [], req_cats, warnings)
        is_wrapper, inner = _unwrap_single_key_wrapper(raw)
        if is_wrapper and depth < 8:
            return _normalize_evidence_inner(inner, req_cats, depth + 1)
        if "canonical_items" in raw and isinstance(raw["canonical_items"], list):
            extracted = []
            _collect_items_from_value(raw["canonical_items"], extracted, warnings, depth + 1)
            return _build_evidence_result("list", extracted, req_cats, warnings)
        extracted = []
        item = _extract_dict_item(raw)
        if item is not None:
            extracted.append(item)
        return _build_evidence_result("dict", extracted, req_cats, warnings)

    return _build_evidence_result("other", [], req_cats, warnings, error="unsupported_input_type")


def normalize_first_party_evidence(
    raw: Any,
    required_categories: Any = None,
) -> dict[str, Any]:
    """Normalize arbitrary first-party evidence inputs into canonical & rich items."""
    req_cats = _normalize_required_categories(required_categories)
    return _normalize_evidence_inner(raw, req_cats, depth=0)


def _stringify_signal_value(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, (list, tuple)):
        parts: list[str] = []
        for elem in val:
            s = _stringify_signal_value(elem)
            if s:
                parts.append(s)
        return ", ".join(parts)
    if isinstance(val, dict):
        if not val:
            return ""
        return json.dumps(val, sort_keys=True, ensure_ascii=False)
    if isinstance(val, (int, float, bool)):
        return str(val)
    return ""


def _collect_ordered_sources(
    profile_or_state: Any,
    research_brief: Any,
    content_type: Any,
) -> list[dict[str, Any]]:
    """Collect non-empty dict sources ordered lowest -> highest precedence."""
    sources: list[dict[str, Any]] = []
    if isinstance(research_brief, dict) and research_brief:
        sources.append(research_brief)
    if isinstance(profile_or_state, dict) and profile_or_state:
        for nested_key in (
            "research_brief",
            "excel_base_brief",
            "initial_inputs",
            "__initial_inputs__",
        ):
            nested = profile_or_state.get(nested_key)
            if isinstance(nested, dict) and nested:
                sources.append(nested)
        sources.append(profile_or_state)
    if isinstance(content_type, str) and content_type.strip():
        sources.append({"content_type": content_type.strip()})
    return sources


def _pick_signal_from_sources(
    sources: list[dict[str, Any]],
    keys: tuple[str, ...],
    *,
    ignore_lower_values: frozenset[str] = frozenset(),
) -> str:
    """Resolve a signal across lowest->highest sources without blanks overriding."""
    resolved = ""
    for src in sources:
        for key in keys:
            if key not in src:
                continue
            cand = _stringify_signal_value(src.get(key))
            if not cand:
                continue
            if ignore_lower_values and cand.strip().lower() in ignore_lower_values:
                continue
            resolved = cand
            break
    return resolved


def _resolve_evidence_input(
    profile_or_state: Any,
    research_brief: Any,
    first_party_evidence: Any,
) -> Any:
    if first_party_evidence is not None:
        return first_party_evidence
    candidates: list[Any] = []
    if isinstance(profile_or_state, dict):
        candidates.append(profile_or_state.get("first_party_evidence"))
        for nested_key in (
            "__initial_inputs__",
            "initial_inputs",
            "excel_base_brief",
            "research_brief",
        ):
            nested = profile_or_state.get(nested_key)
            if isinstance(nested, dict):
                candidates.append(nested.get("first_party_evidence"))
    if isinstance(research_brief, dict):
        candidates.append(research_brief.get("first_party_evidence"))

    for cand in candidates:
        if not _is_empty_value(cand):
            return cand
    return None


def _build_questions_for_site_type(site_type: str) -> list[dict[str, Any]]:
    st = site_type if site_type in _SITE_TYPES_SET else "general"
    specs = _QUESTION_BANK_SPECS[st]
    questions: list[dict[str, Any]] = []
    for idx, (cat, question_text) in enumerate(specs, start=1):
        questions.append(
            {
                "id": f"disc-{st}-{idx:02d}",
                "category": cat,
                "question": question_text,
                "priority": idx,
                "site_type": st,
                "evidence_category": cat,
            }
        )
    return questions


def build_site_discovery_plan(
    profile_or_state: dict[str, Any] | None = None,
    research_brief: dict[str, Any] | None = None,
    first_party_evidence: Any = None,
    required_categories: Any = None,
    content_type: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic per-site discovery plan and normalized evidence report."""
    sources = _collect_ordered_sources(profile_or_state, research_brief, content_type)

    resolved_content_type = _pick_signal_from_sources(
        sources, ("content_type_profile", "content_type", "page_type")
    )
    resolved_site_description = _pick_signal_from_sources(
        sources, ("site_description", "overall_site_description")
    )
    resolved_topic = _pick_signal_from_sources(
        sources, ("topic", "topics", "primary_topic")
    )
    resolved_desired_outcome = _pick_signal_from_sources(
        sources, ("desired_outcome", "target_outcome")
    )
    resolved_location = _pick_signal_from_sources(
        sources,
        ("location", "market", "target_market"),
        ignore_lower_values=frozenset({"global"}),
    )
    resolved_source_notes = _pick_signal_from_sources(
        sources, ("source_text", "source_notes")
    )
    resolved_keyword = _pick_signal_from_sources(
        sources, ("main_keyword", "keyword")
    )

    optional_l1_chunks: list[str] = []
    for l1_key in _OPTIONAL_L1_KEYS:
        val = _pick_signal_from_sources(sources, (l1_key,))
        if val:
            optional_l1_chunks.append(val)

    has_research_brief = False
    if isinstance(research_brief, dict) and bool(research_brief):
        has_research_brief = True
    elif isinstance(profile_or_state, dict):
        if isinstance(profile_or_state.get("research_brief"), dict) and bool(
            profile_or_state["research_brief"]
        ):
            has_research_brief = True
        else:
            for nk in ("initial_inputs", "__initial_inputs__"):
                nv = profile_or_state.get(nk)
                if isinstance(nv, dict) and isinstance(nv.get("research_brief"), dict) and bool(
                    nv["research_brief"]
                ):
                    has_research_brief = True
                    break

    raw_evidence = _resolve_evidence_input(
        profile_or_state, research_brief, first_party_evidence
    )
    prelim_evidence = normalize_first_party_evidence(raw_evidence)

    # Check explicit valid site_type across sources (highest precedence wins)
    explicit_site_type = ""
    for src in sources:
        st_cand = src.get("site_type")
        if isinstance(st_cand, str):
            st_norm = st_cand.strip().lower()
            if st_norm in _SITE_TYPES_SET:
                explicit_site_type = st_norm

    # Serialize signal text for scoring
    signal_parts: list[str] = []
    for part in (
        resolved_site_description,
        resolved_topic,
        resolved_desired_outcome,
        resolved_location,
        resolved_source_notes,
        resolved_keyword,
    ):
        if part:
            signal_parts.append(part)
    signal_parts.extend(optional_l1_chunks)

    # Include research_brief text if present
    rb_dicts: list[dict[str, Any]] = []
    if isinstance(research_brief, dict) and research_brief:
        rb_dicts.append(research_brief)
    if isinstance(profile_or_state, dict) and isinstance(
        profile_or_state.get("research_brief"), dict
    ):
        rb_p = profile_or_state["research_brief"]
        if rb_p and rb_p is not research_brief:
            rb_dicts.append(rb_p)
    for rb in rb_dicts:
        signal_parts.append(json.dumps(rb, sort_keys=True, ensure_ascii=False))

    # Include normalized evidence statements for classification signals
    for item in prelim_evidence["canonical_items"]:
        if item.get("statement"):
            signal_parts.append(item["statement"])

    signal_text = " ".join(signal_parts).lower()

    site_type_scores: dict[str, int] = {st: 0 for st in SITE_TYPES}
    for st, pattern in _SITE_TYPE_PATTERNS.items():
        if signal_text:
            site_type_scores[st] += len(pattern.findall(signal_text))

    ct_lower = resolved_content_type.strip().lower()
    if ct_lower in _CONTENT_TYPE_HINTS:
        hint_st, hint_weight = _CONTENT_TYPE_HINTS[ct_lower]
        site_type_scores[hint_st] += hint_weight

    if explicit_site_type:
        site_type = explicit_site_type
        site_type_confidence = 1.0
    else:
        best_st = "general"
        best_score = 0
        for st in SITE_TYPES:
            sc = site_type_scores[st]
            if sc > best_score:
                best_score = sc
                best_st = st
        total_score = sum(site_type_scores.values())
        if best_score <= 0 or total_score <= 0:
            site_type = "general"
            site_type_confidence = 0.0
        else:
            site_type = best_st
            site_type_confidence = round(best_score / total_score, 2)

    if required_categories is not None:
        effective_required = _normalize_required_categories(required_categories)
    else:
        effective_required = list(DEFAULT_REQUIRED_CATEGORIES[site_type])

    evidence = normalize_first_party_evidence(
        raw_evidence, required_categories=effective_required
    )

    detected_signals: dict[str, bool] = {
        "content_type": bool(resolved_content_type),
        "site_description": bool(resolved_site_description),
        "topic": bool(resolved_topic),
        "desired_outcome": bool(resolved_desired_outcome),
        "location": bool(resolved_location),
        "source_notes": bool(resolved_source_notes),
        "optional_l1_context": bool(optional_l1_chunks),
        "research_brief": bool(has_research_brief),
        "first_party_evidence": bool(evidence["has_evidence"]),
    }
    has_profile_signals = any(detected_signals.values())

    discovery_questions = _build_questions_for_site_type(site_type)

    supplied_str = ", ".join(evidence["supplied_categories"]) or "none"
    missing_str = ", ".join(evidence["missing_categories"]) or "none"
    discovery_summary = (
        f"site_type={site_type} (confidence={site_type_confidence:.2f}); "
        f"evidence_count={evidence['canonical_count']}; "
        f"coverage={evidence['coverage_ratio']:.2f}; "
        f"supplied=[{supplied_str}]; missing=[{missing_str}]"
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "site_type": site_type,
        "site_type_confidence": site_type_confidence,
        "site_type_scores": site_type_scores,
        "detected_signals": detected_signals,
        "has_profile_signals": has_profile_signals,
        "content_type": resolved_content_type,
        "required_categories": list(evidence["required_categories"]),
        "missing_categories": list(evidence["missing_categories"]),
        "evidence": evidence,
        "discovery_questions": discovery_questions,
        "discovery_summary": discovery_summary,
    }


build_discovery_plan = build_site_discovery_plan


def format_site_discovery_prompt_block(
    plan: dict[str, Any] | None,
    max_chars: int = 2000,
) -> str:
    """Format a metadata-only prompt block from a discovery plan.

    Never includes raw evidence statements or source values. Truncates cleanly
    to `max_chars`.
    """
    if not isinstance(plan, dict) or not plan or max_chars <= 0:
        return ""

    site_type = str(plan.get("site_type") or "general")
    try:
        confidence = float(plan.get("site_type_confidence") or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0

    ev = plan.get("evidence") if isinstance(plan.get("evidence"), dict) else {}
    supplied = [
        str(c).strip()
        for c in (ev.get("supplied_categories") or [])
        if isinstance(c, str) and c.strip()
    ]
    missing = [
        str(c).strip()
        for c in (plan.get("missing_categories") or ev.get("missing_categories") or [])
        if isinstance(c, str) and c.strip()
    ]
    canonical_count = int(ev.get("canonical_count") or 0)
    coverage = float(ev.get("coverage_ratio") or 0.0)

    lines: list[str] = [
        f"Site Type: {site_type} (confidence: {confidence:.2f})",
        f"Evidence Coverage: {canonical_count} item(s), ratio {coverage:.2f}",
        f"Supplied Categories: {', '.join(supplied) if supplied else 'none'}",
        f"Missing Required Categories: {', '.join(missing) if missing else 'none'}",
        "Site-Owner Discovery Questions (do not guess or extrapolate unverified answers):",
    ]

    questions = plan.get("discovery_questions")
    if isinstance(questions, list):
        for q in questions:
            if not isinstance(q, dict):
                continue
            qid = str(q.get("id") or "").strip()
            qcat = str(q.get("category") or q.get("evidence_category") or "").strip()
            qprio = q.get("priority")
            qtext = str(q.get("question") or "").strip()
            if qid and qtext:
                lines.append(f"- [P{qprio}] {qid} ({qcat}): {qtext}")

    rendered = "\n".join(lines)
    if len(rendered) <= max_chars:
        return rendered
    if max_chars <= 3:
        return rendered[:max_chars]
    return rendered[: max_chars - 3].rstrip() + "..."
