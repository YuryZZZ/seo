#!/usr/bin/env python3
"""Per-Website Evidence Extractor & Dynamic AI Interview Engine (TASK-265).

Stdlib-only engine that eliminates generic boilerplate discovery questions by:
  1. Extracting candidate first-party evidence items and site context directly
     from structured website page records (`extract_evidence_from_site_content`).
  2. Generating site-specific, keyword-specific interview questions targeting
     the exact missing L4-904 evidence categories — via an optional injected
     `llm_callable` or a rich site-context-aware deterministic fallback
     (`generate_tailored_questions`).
  3. Compiling owner Q&A answers plus user-verified extracted claims into
     canonical `first_party_evidence` normalized through `site_discovery` with
     an L4-904 readiness summary and SHA-256 fingerprint
     (`compile_interview_answers_to_evidence`).

Strictly offline/local (zero GCP, zero implicit network calls, zero paid APIs,
strict RFC-8259 `allow_nan=False`, guarded `urlparse`, timezone-aware UTC).
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable
from urllib.parse import urlparse

# Ensure sibling `site_discovery` module is importable regardless of cwd / sys.path.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import site_discovery as sd  # noqa: E402

SCHEMA_VERSION = "evidence_interview_v1"
DEFAULT_MIN_EVIDENCE_FOR_L4_904 = 3
DEFAULT_MIN_CATEGORIES_FOR_L4_904 = 2

_BOILERPLATE_SENTENCE_RE = re.compile(
    r"(?:cookie\s+policy|accept\s+all\s+cookies|privacy\s+preferences|"
    r"all\s+rights\s+reserved|skip\s+to\s+(?:main\s+)?content|"
    r"subscribe\s+to\s+our\s+newsletter|follow\s+us\s+on)",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_LOCATION_RE = re.compile(
    r"\b(?:United Kingdom|UK|London|Manchester|Birmingham|Leeds|Bristol|Glasgow|"
    r"Edinburgh|Liverpool|Sheffield|United States|USA|New York|San Francisco|"
    r"Chicago|Austin|Toronto|Sydney|Melbourne|Dublin|Singapore|Europe|EMEA|APAC)\b"
)
_SKIP_ANSWER_TOKENS: frozenset[str] = frozenset(
    {"", "n/a", "na", "none", "skip", "pass", "todo", "tbd", "unknown", "-"}
)

_ROLE_CATEGORY_HINTS: dict[str, str] = {
    "case_study": "case_study",
    "reviews": "testimonial",
    "pricing": "pricing",
    "about": "team",
    "service": "process",
    "contact": "policy",
}

_REQUIRED_CATEGORIES_BY_SITE_TYPE: dict[str, tuple[str, ...]] = {
    "local_service": ("credential", "measurement", "testimonial", "pricing", "process"),
    "b2b_saas": ("measurement", "case_study", "product", "credential", "policy"),
    "professional_services": ("credential", "case_study", "process", "testimonial", "policy"),
    "ecommerce": ("product", "pricing", "shipping", "testimonial", "policy"),
    "editorial_media": ("credential", "research", "team", "case_study", "measurement"),
    "general": ("measurement", "case_study", "credential", "testimonial", "policy"),
}


def _resolve_item_category(rich_item: dict[str, Any]) -> str:
    """Prefer explicit canonical category in `type`, falling back to text-classified `category`."""
    explicit = sd.normalize_evidence_type(rich_item.get("type"))
    if explicit in sd.EVIDENCE_CATEGORIES and explicit != "other":
        return explicit
    derived = str(rich_item.get("category") or "").strip().lower()
    if derived in sd.EVIDENCE_CATEGORIES:
        return derived
    return "other"


def _resolve_covered_and_missing(
    normalized: dict[str, Any],
    required_categories: list[str],
) -> tuple[list[str], list[str], float]:
    """Compute covered/missing categories honoring explicit canonical item types."""
    covered_set: set[str] = set()
    for rich in normalized.get("rich_items") or ():
        if isinstance(rich, dict):
            covered_set.add(_resolve_item_category(rich))
    covered = sorted(covered_set)
    missing = [c for c in required_categories if c not in covered_set]
    if required_categories:
        ratio = round((len(required_categories) - len(missing)) / len(required_categories), 2)
    else:
        ratio = 1.0 if normalized.get("canonical_count", 0) > 0 else 0.0
    return covered, missing, ratio


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _safe_urlparse(value: Any) -> Any:
    """Parse URL safely, rejecting non-strings, control chars, malformed IPv6, and bad ports."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
        _ = parsed.port
        return parsed
    except ValueError:
        return None


def _extract_domain(site_url: str, pages: list[dict[str, Any]] | None = None) -> str:
    parsed = _safe_urlparse(site_url)
    if parsed is not None:
        if parsed.netloc:
            return parsed.netloc.lower()
        if parsed.path and "." in parsed.path and "/" not in parsed.path:
            return parsed.path.lower()
    for page in pages or ():
        if not isinstance(page, dict):
            continue
        p_parsed = _safe_urlparse(page.get("url"))
        if p_parsed is not None and p_parsed.netloc:
            return p_parsed.netloc.lower()
    return ""


def _humanize_domain(domain: str) -> str:
    if not domain:
        return "your business"
    host = domain.split(":", 1)[0].lower()
    if host.startswith("www."):
        host = host[4:]
    stem = host.split(".", 1)[0]
    parts = [p for p in re.split(r"[-_]+", stem) if p]
    return " ".join(p.capitalize() for p in parts) if parts else domain


def _clean_text(value: Any, max_len: int = 360) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+", " ", value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


def _item_fingerprint(item_type: str, statement: str, source: str) -> str:
    payload = json.dumps(
        [item_type, statement, source],
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _clamp_confidence(val: float) -> float:
    if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val):
        return 0.65
    return round(max(0.1, min(0.99, float(val))), 2)


def _flatten_json_ld(raw_json_ld: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []

    def _walk(obj: Any, depth: int = 0) -> None:
        if depth > 6 or obj is None:
            return
        if isinstance(obj, str):
            stripped = obj.strip()
            if stripped.startswith(("{", "[")):
                try:
                    parsed = json.loads(stripped, parse_constant=_reject_non_finite_constant)
                    _walk(parsed, depth + 1)
                except (json.JSONDecodeError, ValueError, RecursionError):
                    return
            return
        if isinstance(obj, list):
            for entry in obj:
                _walk(entry, depth + 1)
            return
        if isinstance(obj, dict):
            if "@graph" in obj and isinstance(obj["@graph"], list):
                _walk(obj["@graph"], depth + 1)
            if "@type" in obj or "name" in obj or "aggregateRating" in obj or "offers" in obj:
                nodes.append(obj)

    _walk(raw_json_ld)
    return nodes


def _extract_brand_from_title(title: str) -> str:
    cleaned = _clean_text(title, max_len=140)
    if not cleaned:
        return ""
    for sep in (" | ", " - ", " — ", " – "):
        if sep in cleaned:
            tail = cleaned.rsplit(sep, 1)[-1].strip()
            if 2 <= len(tail) <= 48:
                return tail
    return ""


def _extract_from_json_ld(
    nodes: list[dict[str, Any]],
    source_url: str,
    page_role: str,
) -> tuple[list[dict[str, Any]], str, list[str], list[str]]:
    """Extract evidence candidates, brand name, services, and locations from JSON-LD."""
    candidates: list[dict[str, Any]] = []
    brand_name = ""
    services: list[str] = []
    locations: list[str] = []

    for node in nodes:
        raw_type = node.get("@type")
        types = [raw_type] if isinstance(raw_type, str) else [t for t in (raw_type or []) if isinstance(t, str)]
        types_lower = {t.lower() for t in types}
        name = _clean_text(node.get("name"), max_len=120)

        if not brand_name and name and types_lower & {
            "organization",
            "localbusiness",
            "professionalservice",
            "corporation",
            "legalservice",
            "homeandconstructionbusiness",
            "softwareapplication",
        }:
            brand_name = name

        if name and types_lower & {"service", "product", "softwareapplication"}:
            services.append(name)
            desc = _clean_text(node.get("description"), max_len=240)
            if desc and len(desc) >= 20:
                stmt = f"{name}: {desc}"
                cat = sd.classify_evidence_text(stmt)
                if cat == "other":
                    cat = "product" if "product" in types_lower or "softwareapplication" in types_lower else "process"
                candidates.append(
                    {
                        "type": cat,
                        "statement": stmt,
                        "source": source_url,
                        "confidence": 0.80,
                        "page_role": page_role,
                    }
                )

        # Area served / address locations
        area = node.get("areaServed")
        if isinstance(area, str) and area.strip():
            locations.append(_clean_text(area, max_len=80))
        elif isinstance(area, dict) and isinstance(area.get("name"), str):
            locations.append(_clean_text(area["name"], max_len=80))
        elif isinstance(area, list):
            for entry in area:
                if isinstance(entry, str) and entry.strip():
                    locations.append(_clean_text(entry, max_len=80))
                elif isinstance(entry, dict) and isinstance(entry.get("name"), str):
                    locations.append(_clean_text(entry["name"], max_len=80))

        addr = node.get("address")
        if isinstance(addr, dict):
            for field in ("addressLocality", "addressRegion", "addressCountry"):
                val = addr.get(field)
                if isinstance(val, str) and val.strip():
                    locations.append(_clean_text(val, max_len=80))

        # AggregateRating -> testimonial
        agg = node.get("aggregateRating") if isinstance(node.get("aggregateRating"), dict) else (
            node if "aggregaterating" in types_lower else None
        )
        if isinstance(agg, dict):
            rating_val = agg.get("ratingValue")
            best_val = agg.get("bestRating", 5)
            rev_count = agg.get("reviewCount") or agg.get("ratingCount")
            if rating_val is not None:
                subject = name or brand_name or "This business"
                count_part = f" across {rev_count} reviews" if rev_count is not None else ""
                stmt = _clean_text(f"{subject} is rated {rating_val}/{best_val}{count_part}.")
                candidates.append(
                    {
                        "type": "testimonial",
                        "statement": stmt,
                        "source": source_url,
                        "confidence": 0.92,
                        "page_role": page_role,
                    }
                )

        # Individual Review -> testimonial
        if "review" in types_lower:
            body = _clean_text(node.get("reviewBody") or node.get("description"), max_len=240)
            if body and len(body) >= 18:
                author = node.get("author")
                author_name = (
                    _clean_text(author.get("name"), max_len=60)
                    if isinstance(author, dict)
                    else _clean_text(author, max_len=60)
                )
                stmt = f'Client review ({author_name}): "{body}"' if author_name else f'Client review: "{body}"'
                candidates.append(
                    {
                        "type": "testimonial",
                        "statement": _clean_text(stmt),
                        "source": source_url,
                        "confidence": 0.86,
                        "page_role": page_role,
                    }
                )

        # Offers -> pricing
        offers = node.get("offers")
        offer_list = offers if isinstance(offers, list) else ([offers] if isinstance(offers, dict) else [])
        if "offer" in types_lower:
            offer_list.append(node)
        for offer in offer_list:
            if not isinstance(offer, dict):
                continue
            price = offer.get("price")
            if price is None:
                price = offer.get("lowPrice")
            if price is not None:
                currency = _clean_text(offer.get("priceCurrency") or "", max_len=10)
                offer_name = _clean_text(offer.get("name") or name or "Service offering", max_len=100)
                high_price = offer.get("highPrice")
                price_str = f"{currency} {price}-{high_price}".strip() if high_price is not None else f"{currency} {price}".strip()
                stmt = _clean_text(f"{offer_name} pricing starts at {price_str}.")
                candidates.append(
                    {
                        "type": "pricing",
                        "statement": stmt,
                        "source": source_url,
                        "confidence": 0.88,
                        "page_role": page_role,
                    }
                )

        # Credentials / awards / memberOf / foundingDate
        for field_name, label, cat in (
            ("hasCredential", "Credential", "credential"),
            ("award", "Award", "credential"),
            ("memberOf", "Accredited member of", "credential"),
        ):
            raw_val = node.get(field_name)
            items = raw_val if isinstance(raw_val, list) else ([raw_val] if raw_val else [])
            for item in items:
                val_text = (
                    _clean_text(item.get("name") or item.get("credentialCategory"), max_len=160)
                    if isinstance(item, dict)
                    else _clean_text(item, max_len=160)
                )
                if val_text:
                    subject = name or brand_name or "Organization"
                    candidates.append(
                        {
                            "type": cat,
                            "statement": _clean_text(f"{subject} — {label}: {val_text}."),
                            "source": source_url,
                            "confidence": 0.88,
                            "page_role": page_role,
                        }
                    )

        founding = _clean_text(node.get("foundingDate"), max_len=40)
        if founding:
            subject = name or brand_name or "Organization"
            candidates.append(
                {
                    "type": "team",
                    "statement": _clean_text(f"{subject} established in {founding}."),
                    "source": source_url,
                    "confidence": 0.85,
                    "page_role": page_role,
                }
            )

    return candidates, brand_name, services, locations


def extract_evidence_from_site_content(pages: list[dict[str, Any]], site_url: str) -> dict[str, Any]:
    """Parse structured page records to auto-extract candidate first-party evidence & site profile."""
    safe_pages = [p for p in (pages or []) if isinstance(p, dict)]
    safe_site_url = _clean_text(site_url, max_len=300)
    domain = _extract_domain(safe_site_url, safe_pages)

    raw_candidates: list[dict[str, Any]] = []
    brand_name = ""
    services: list[str] = []
    locations: list[str] = []
    page_roles_found: list[str] = []
    summary_text_chunks: list[str] = []

    for page in safe_pages:
        page_url = _clean_text(page.get("url"), max_len=300) or safe_site_url or "site_content"
        page_role = _clean_text(page.get("page_role") or "other", max_len=40).lower() or "other"
        if page_role not in page_roles_found:
            page_roles_found.append(page_role)

        title = _clean_text(page.get("title"), max_len=160)
        meta_desc = _clean_text(page.get("meta_description"), max_len=240)
        if title:
            summary_text_chunks.append(title)
            if not brand_name and page_role in ("home", "about", "other"):
                extracted_brand = _extract_brand_from_title(title)
                if extracted_brand:
                    brand_name = extracted_brand
        if meta_desc:
            summary_text_chunks.append(meta_desc)

        # Headings -> capture service names and context
        raw_headings = page.get("headings")
        headings: list[str] = []
        if isinstance(raw_headings, list):
            for h in raw_headings:
                if isinstance(h, str):
                    cleaned_h = _clean_text(h, max_len=140)
                    if cleaned_h:
                        headings.append(cleaned_h)
                elif isinstance(h, dict):
                    cleaned_h = _clean_text(h.get("text") or h.get("title"), max_len=140)
                    if cleaned_h:
                        headings.append(cleaned_h)
        for h in headings[:12]:
            summary_text_chunks.append(h)
            if page_role == "service" and 3 <= len(h) <= 80:
                services.append(h)

        # JSON-LD structured extraction
        ld_nodes = _flatten_json_ld(page.get("json_ld"))
        if ld_nodes:
            ld_cands, ld_brand, ld_services, ld_locs = _extract_from_json_ld(
                ld_nodes, source_url=page_url, page_role=page_role
            )
            raw_candidates.extend(ld_cands)
            if not brand_name and ld_brand:
                brand_name = ld_brand
            services.extend(ld_services)
            locations.extend(ld_locs)

        # Text blocks sentence extraction
        raw_blocks = page.get("text_blocks")
        blocks: list[str] = []
        if isinstance(raw_blocks, str):
            blocks = [raw_blocks]
        elif isinstance(raw_blocks, list):
            blocks = [b for b in raw_blocks if isinstance(b, str)]

        for block in blocks:
            for loc_match in _LOCATION_RE.findall(block):
                locations.append(loc_match)
            for raw_sentence in _SENTENCE_SPLIT_RE.split(block):
                sentence = _clean_text(raw_sentence, max_len=320)
                if len(sentence) < 20 or _BOILERPLATE_SENTENCE_RE.search(sentence):
                    continue
                summary_text_chunks.append(sentence)
                cat = sd.classify_evidence_text(sentence)
                role_hint = _ROLE_CATEGORY_HINTS.get(page_role, "")

                if cat == "other":
                    # Promote concrete factual sentences from high-signal roles
                    if page_role in ("case_study", "reviews", "pricing") and (
                        re.search(r"\d", sentence) or '"' in sentence or len(sentence) >= 45
                    ):
                        cat = role_hint
                    else:
                        continue

                conf = 0.70
                if role_hint and cat == role_hint:
                    conf += 0.12
                if re.search(r"\d+(?:\.\d+)?\s*(?:%|[£$€]|hours?|days?|years?|ms|sla)", sentence, re.I):
                    conf += 0.08
                if cat in ("credential", "measurement", "case_study", "testimonial", "pricing"):
                    conf += 0.04

                raw_candidates.append(
                    {
                        "type": cat,
                        "statement": sentence,
                        "source": page_url,
                        "confidence": _clamp_confidence(conf),
                        "page_role": page_role,
                    }
                )

    # Deduplicate services & locations cleanly (order-preserving, case-insensitive)
    def _dedupe_strs(seq: list[str], limit: int) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in seq:
            cleaned = _clean_text(item, max_len=100)
            key = cleaned.lower()
            if cleaned and key not in seen:
                seen.add(key)
                out.append(cleaned)
                if len(out) >= limit:
                    break
        return out

    unique_services = _dedupe_strs(services, limit=10)
    unique_locations = _dedupe_strs(locations, limit=6)
    resolved_brand = brand_name or _humanize_domain(domain)

    # Deduplicate candidates keeping highest confidence per (type, lowered statement, source)
    deduped_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for cand in raw_candidates:
        norm_type = sd.normalize_evidence_type(cand.get("type")) or sd.classify_evidence_text(
            cand.get("statement", "")
        )
        stmt = _clean_text(cand.get("statement"), max_len=320)
        src = _clean_text(cand.get("source"), max_len=300) or safe_site_url or "site_content"
        if not stmt:
            continue
        key = (norm_type, stmt.lower(), src)
        conf = _clamp_confidence(float(cand.get("confidence", 0.68)))
        item = {
            "type": norm_type,
            "statement": stmt,
            "source": src,
            "confidence": conf,
            "verified": False,
            "origin": "extracted",
            "fingerprint": _item_fingerprint(norm_type, stmt, src),
            "page_role": str(cand.get("page_role") or "other"),
        }
        prev = deduped_map.get(key)
        if prev is None or item["confidence"] > prev["confidence"]:
            deduped_map[key] = item

    extracted_evidence = sorted(
        deduped_map.values(),
        key=lambda x: (-x["confidence"], x["type"], x["statement"].lower()),
    )

    # Derive site_type using site_discovery
    profile_probe: dict[str, Any] = {
        "site_base_url": safe_site_url,
        "site_description": " ".join(summary_text_chunks[:25])[:2000],
        "topic": ", ".join(unique_services[:5]),
        "location": unique_locations[0] if unique_locations else "",
    }
    discovery_plan = sd.build_site_discovery_plan(profile_probe)

    categories_found = sorted({item["type"] for item in extracted_evidence})
    site_profile = {
        "site_url": safe_site_url,
        "domain": domain,
        "brand_name": resolved_brand,
        "site_type": discovery_plan["site_type"],
        "site_type_confidence": discovery_plan["site_type_confidence"],
        "services_detected": unique_services,
        "locations_detected": unique_locations,
        "page_roles_found": page_roles_found,
        "pages_analyzed": len(safe_pages),
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "site_url": safe_site_url,
        "domain": domain,
        "pages_analyzed": len(safe_pages),
        "site_profile": site_profile,
        "extracted_evidence": extracted_evidence,
        "extracted_count": len(extracted_evidence),
        "categories_found": categories_found,
        "generated_at_utc": _utc_now_iso(),
    }


def _build_tailored_deterministic_question(
    category: str,
    brand: str,
    domain: str,
    keyword: str,
    services: list[str],
    locations: list[str],
    unverified_sample: str,
) -> tuple[str, str, str]:
    """Build concrete, business-specific question, rationale, and answer hint for one category."""
    kw_label = keyword or (services[0] if services else "your core offering")
    svc_clause = f" (such as {', '.join(services[:2])})" if services else ""
    loc_clause = f" in {', '.join(locations[:2])}" if locations else ""
    site_ref = f"{brand} ({domain})" if domain and domain.lower() not in brand.lower() else brand

    if unverified_sample:
        verify_hint = f"Confirm or refine extracted claim: \"{unverified_sample[:140]}\""
    else:
        verify_hint = "Include concrete numbers, dates, and a verifiable source/URL or internal record."

    templates: dict[str, tuple[str, str]] = {
        "credential": (
            f"Which formal accreditations, licences, or professional memberships back {site_ref} for '{kw_label}'{loc_clause} (including registration numbers or issuing bodies)?",
            f"Grounds E-E-A-T authority for '{kw_label}' with verifiable credentials rather than generic claims.",
        ),
        "measurement": (
            f"What first-party performance metrics or SLA outcomes has {site_ref} actually measured for '{kw_label}'{svc_clause} (e.g. turnaround time, success rate, cost savings, sample size, and timeframe)?",
            f"Replaces unsupported superlatives in L4-904 with audited quantitative proof specific to {brand}.",
        ),
        "case_study": (
            f"Share one concrete client project or engagement where {site_ref} delivered '{kw_label}'{loc_clause}: what was the starting problem, what actions did your team take, and what measurable result followed?",
            f"Provides an original first-party case study directly matching '{kw_label}' search intent.",
        ),
        "testimonial": (
            f"What verified customer feedback or public review rating can {site_ref} cite for '{kw_label}'{svc_clause} (including platform/date or client sector)?",
            f"Adds attributable social proof for {brand} without fabricating quotes.",
        ),
        "pricing": (
            f"How does {site_ref} structure pricing, fee ranges, or quotes for '{kw_label}'{svc_clause}{loc_clause}, and what main factors change the final cost?",
            f"Answers commercial buyer questions transparently using {brand}'s real pricing model.",
        ),
        "process": (
            f"Walk through {site_ref}'s exact step-by-step delivery workflow and typical timeline for '{kw_label}'{svc_clause}, including quality checks or handover milestones.",
            f"Differentiates {brand}'s real operational methodology from generic industry advice.",
        ),
        "product": (
            f"What specific tools, technical specifications, deliverables, or product guarantees are included when a client engages {site_ref} for '{kw_label}'{svc_clause}?",
            f"Grounds product/deliverable sections with concrete first-party specs for {brand}.",
        ),
        "policy": (
            f"What warranty, compliance standards, insurance cover, or service guarantees govern '{kw_label}' work delivered by {site_ref}{loc_clause}?",
            f"Establishes buyer trust and regulatory accuracy for {brand}.",
        ),
        "shipping": (
            f"What exact dispatch cutoffs, delivery timeframes, tracking options, and return windows apply to '{kw_label}' orders from {site_ref}{loc_clause}?",
            f"Prevents fabricated fulfilment promises on commercial pages for {brand}.",
        ),
        "research": (
            f"Has {site_ref} published internal data, audits, or original research related to '{kw_label}' (including methodology, dataset size, and publication year)?",
            f"Supplies high-information-gain primary research citations for GEO.",
        ),
        "team": (
            f"Who leads '{kw_label}' delivery at {site_ref}{svc_clause} — what are their roles, years of hands-on experience, and relevant qualifications?",
            f"Strengthens author and practitioner E-E-A-T signals on {domain or brand}.",
        ),
        "partner": (
            f"Which named technology integrations, supplier partnerships, or approved ecosystems does {site_ref} actively support for '{kw_label}'?",
            f"Documents verified ecosystem capabilities for {brand}.",
        ),
    }

    q_text, rationale = templates.get(
        category,
        (
            f"What concrete, verifiable first-party evidence specific to {site_ref} should be cited for '{kw_label}'{loc_clause} under category '{category}'?",
            f"Supplies grounded first-party proof for L4-904 on {brand}.",
        ),
    )
    if unverified_sample:
        q_text = (
            f"We spotted an unverified claim on {site_ref}: \"{unverified_sample[:140]}\". "
            f"Is this accurate for '{kw_label}', and what exact source/date or additional {category} detail can we cite?"
        )
    return q_text, rationale, verify_hint


def _parse_llm_questions_response(raw_response: Any) -> list[dict[str, Any]]:
    """Parse structured questions returned by an injected llm_callable safely."""
    parsed: Any = raw_response
    if isinstance(raw_response, str):
        text = raw_response.strip()
        fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.S | re.I)
        if fenced:
            text = fenced.group(1).strip()
        parsed = json.loads(text, parse_constant=_reject_non_finite_constant)

    if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
        items = parsed["questions"]
    elif isinstance(parsed, list):
        items = parsed
    else:
        raise ValueError("LLM response must be a JSON list or {'questions': [...]}")

    normalized: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        q_text = _clean_text(item.get("question"), max_len=400)
        if not q_text:
            continue
        cat_raw = item.get("category") or item.get("evidence_category") or "other"
        cat = sd.normalize_evidence_type(cat_raw) or "other"
        if cat not in sd.EVIDENCE_CATEGORIES:
            cat = "other"
        normalized.append(
            {
                "category": cat,
                "question": q_text,
                "why_it_matters": _clean_text(item.get("why_it_matters") or item.get("rationale"), max_len=240),
                "answer_hint": _clean_text(item.get("answer_hint") or item.get("hint"), max_len=220),
            }
        )
    if not normalized:
        raise ValueError("LLM response contained zero valid questions")
    return normalized


_INTERVIEW_PROMPT_CACHE: dict[tuple[str, str], tuple[float, str]] = {}
_INTERVIEW_PROMPT_CACHE_TTL_S = 60.0
_DEFAULT_INTERVIEW_PROMPT_PREFIX = (
    "Generate thorough, site-specific first-party evidence interview questions as JSON "
    '{"questions": [{"category": "...", "question": "...", "why_it_matters": "...", "answer_hint": "..."}]}.\n'
    "Rules: tailor every question to the exact brand, domain, services, locations, and target keyword below; "
    "cover every category in missing_categories; never fabricate facts or statistics."
)
_INTERVIEW_EVOLVED_PROMPT_NAME = "waterfall_v2.EVIDENCE.interview_qgen.turn_0_initial.evolved"


def _maybe_load_evolved_interview_prompt() -> str:
    """Return promoted Langfuse prompt prefix for evidence interview qgen when configured."""
    if str(os.environ.get("WATERFALL_DISABLE_EVOLVED_PROMPTS", "")).strip().lower() in ("1", "true", "yes"):
        return _DEFAULT_INTERVIEW_PROMPT_PREFIX
    host = (os.environ.get("LANGFUSE_HOST") or os.environ.get("SEO_LANGFUSE_HOST") or "").strip()
    pub = (os.environ.get("LANGFUSE_PUBLIC_KEY") or os.environ.get("SEO_LANGFUSE_PUBLIC_KEY") or "").strip()
    sec = (os.environ.get("LANGFUSE_SECRET_KEY") or os.environ.get("SEO_LANGFUSE_SECRET_KEY") or "").strip()
    if not (host and pub and sec):
        return _DEFAULT_INTERVIEW_PROMPT_PREFIX
    label = (os.environ.get("WATERFALL_EVOLVED_PROMPT_LABEL") or "production").strip() or "production"
    cache_key = (host, label)
    now = time.monotonic()
    cached = _INTERVIEW_PROMPT_CACHE.get(cache_key)
    if cached is not None and (now - cached[0]) < _INTERVIEW_PROMPT_CACHE_TTL_S:
        return cached[1]
    resolved = _DEFAULT_INTERVIEW_PROMPT_PREFIX
    try:
        import importlib.util

        lf_path = Path(__file__).resolve().parent / "langfuse_client_v2.py"
        if lf_path.exists():
            spec = importlib.util.spec_from_file_location("wf2_ev_lf_prompt", str(lf_path))
            if spec and spec.loader:
                lf_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(lf_mod)
                lf_client = lf_mod.LangfuseClientV2(dry_run=False)
                resp = lf_client.get_prompt(_INTERVIEW_EVOLVED_PROMPT_NAME, label=label)
                if isinstance(resp, dict) and resp.get("ok"):
                    data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
                    raw_p = data.get("prompt")
                    parsed = json.loads(raw_p, parse_constant=_reject_non_finite_constant) if isinstance(raw_p, str) else raw_p
                    if isinstance(parsed, dict):
                        dp = parsed.get("dynamic_prompt")
                        if isinstance(dp, str) and dp.strip():
                            resolved = dp.strip()
    except Exception:
        resolved = _DEFAULT_INTERVIEW_PROMPT_PREFIX
    _INTERVIEW_PROMPT_CACHE[cache_key] = (now, resolved)
    return resolved


def generate_tailored_questions(
    site_url: str,
    keyword: str,
    site_profile: dict[str, Any] | None,
    extracted_evidence: list[dict[str, Any]] | None,
    existing_evidence: list[dict[str, Any]] | None,
    llm_callable: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Compute missing L4-904 evidence categories and generate site- & keyword-specific questions."""
    safe_site_url = _clean_text(site_url, max_len=300)
    safe_keyword = _clean_text(keyword, max_len=160)
    profile = dict(site_profile) if isinstance(site_profile, dict) else {}

    domain = _clean_text(profile.get("domain"), max_len=160) or _extract_domain(safe_site_url)
    brand = _clean_text(profile.get("brand_name"), max_len=120) or _humanize_domain(domain)
    services = [
        _clean_text(s, max_len=100)
        for s in (profile.get("services_detected") or [])
        if isinstance(s, str) and s.strip()
    ]
    locations = [
        _clean_text(loc, max_len=80)
        for loc in (profile.get("locations_detected") or [])
        if isinstance(loc, str) and loc.strip()
    ]

    # Classify site type if not explicitly provided
    raw_site_type = str(profile.get("site_type") or "").strip().lower()
    if raw_site_type in sd.SITE_TYPES:
        site_type = raw_site_type
    else:
        plan_input = {
            "site_base_url": safe_site_url,
            "topic": safe_keyword,
            "site_description": " ".join(services),
            "location": locations[0] if locations else "",
        }
        site_type = sd.build_site_discovery_plan(plan_input)["site_type"]

    explicit_required = profile.get("required_categories")
    if isinstance(explicit_required, (list, tuple)) and explicit_required:
        required_categories = [
            c.strip().lower() for c in explicit_required if isinstance(c, str) and c.strip()
        ]
    else:
        required_categories = list(
            _REQUIRED_CATEGORIES_BY_SITE_TYPE.get(site_type, _REQUIRED_CATEGORIES_BY_SITE_TYPE["general"])
        )

    # Separate verified evidence (already counts as covered) vs unverified extracted candidates
    verified_pool: list[dict[str, Any]] = []
    for item in (existing_evidence or []):
        if isinstance(item, dict) and item.get("verified") is not False:
            verified_pool.append(item)

    unverified_by_cat: dict[str, list[dict[str, Any]]] = {}
    unverified_count = 0
    for item in (extracted_evidence or []):
        if not isinstance(item, dict):
            continue
        if item.get("verified") is True:
            verified_pool.append(item)
        else:
            unverified_count += 1
            cat = sd.normalize_evidence_type(item.get("type")) or sd.classify_evidence_text(
                str(item.get("statement") or "")
            )
            unverified_by_cat.setdefault(cat, []).append(item)

    norm_verified = sd.normalize_first_party_evidence(
        verified_pool, required_categories=required_categories
    )
    covered_categories, missing_categories, _ = _resolve_covered_and_missing(
        norm_verified, required_categories
    )

    # Target categories = all missing required categories (plus unverified extracted categories needing sign-off)
    target_categories: list[str] = list(missing_categories)
    for cat in sorted(unverified_by_cat.keys()):
        if cat not in target_categories and cat not in covered_categories and cat != "other":
            target_categories.append(cat)
    if not target_categories:
        # Even if required categories are covered, offer 2 enrichment follow-ups for high-value proof
        for extra_cat in ("case_study", "measurement", "pricing", "process"):
            if extra_cat not in target_categories:
                target_categories.append(extra_cat)
            if len(target_categories) >= 2:
                break

    generation_mode = "deterministic"
    llm_fallback_reason = ""
    ai_questions_by_cat: dict[str, dict[str, Any]] = {}

    if llm_callable is not None:
        prompt_payload = {
            "brand_name": brand,
            "domain": domain,
            "site_url": safe_site_url,
            "keyword": safe_keyword,
            "site_type": site_type,
            "services_detected": services[:6],
            "locations_detected": locations[:4],
            "covered_categories": covered_categories,
            "missing_categories": target_categories,
            "unverified_categories_detected": sorted(unverified_by_cat.keys()),
        }
        prompt_prefix = _maybe_load_evolved_interview_prompt()
        prompt = (
            f"{prompt_prefix}\n"
            f"CONTEXT:\n{json.dumps(prompt_payload, ensure_ascii=False, allow_nan=False)}"
        )
        try:
            raw_ai = llm_callable(prompt)
            parsed_ai = _parse_llm_questions_response(raw_ai)
            for item in parsed_ai:
                cat = item["category"]
                if cat not in ai_questions_by_cat:
                    ai_questions_by_cat[cat] = item
            if all(cat in ai_questions_by_cat for cat in target_categories):
                generation_mode = "ai"
            else:
                generation_mode = "ai_with_deterministic_fill"
        except Exception as exc:
            generation_mode = "deterministic"
            llm_fallback_reason = f"{type(exc).__name__}: {exc}"

    questions: list[dict[str, Any]] = []
    for idx, cat in enumerate(target_categories, start=1):
        unverified_items = unverified_by_cat.get(cat, [])
        unverified_sample = _clean_text(unverified_items[0].get("statement"), max_len=160) if unverified_items else ""

        if cat in ai_questions_by_cat:
            ai_item = ai_questions_by_cat[cat]
            q_text = ai_item["question"]
            why = ai_item["why_it_matters"] or f"Fills missing '{cat}' evidence for L4-904 on {brand}."
            hint = ai_item["answer_hint"] or "Provide verifiable facts, figures, and source references."
            src_mode = "ai"
        else:
            q_text, why, hint = _build_tailored_deterministic_question(
                category=cat,
                brand=brand,
                domain=domain,
                keyword=safe_keyword,
                services=services,
                locations=locations,
                unverified_sample=unverified_sample,
            )
            src_mode = "deterministic"

        q_id = f"iq-{site_type}-{idx:02d}-{cat}"
        questions.append(
            {
                "id": q_id,
                "category": cat,
                "evidence_category": cat,
                "question": q_text,
                "why_it_matters": why,
                "answer_hint": hint,
                "priority": idx,
                "source_mode": src_mode,
                "needs_verification": bool(unverified_items),
                "site_url": safe_site_url,
                "keyword": safe_keyword,
                "target_services": services[:4],
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "site_url": safe_site_url,
        "domain": domain,
        "brand_name": brand,
        "keyword": safe_keyword,
        "site_type": site_type,
        "required_categories": required_categories,
        "covered_categories": covered_categories,
        "missing_categories": missing_categories,
        "unverified_extracted_count": unverified_count,
        "generation_mode": generation_mode,
        "llm_fallback_reason": llm_fallback_reason,
        "questions": questions,
        "question_count": len(questions),
        "generated_at_utc": _utc_now_iso(),
    }


def compile_interview_answers_to_evidence(
    site_url: str,
    qa_pairs: list[dict[str, Any]] | None,
    verified_extracted: list[dict[str, Any]] | None,
    *,
    site_type: str = "general",
    required_categories: list[str] | None = None,
) -> dict[str, Any]:
    """Compile answered Q&A pairs + user-verified extracted claims into canonical first_party_evidence."""
    safe_site_url = _clean_text(site_url, max_len=300)
    domain = _extract_domain(safe_site_url)
    default_interview_source = f"owner_interview:{domain or safe_site_url or 'local'}"

    resolved_site_type = site_type.strip().lower() if isinstance(site_type, str) and site_type.strip().lower() in sd.SITE_TYPES else "general"
    if isinstance(required_categories, (list, tuple)) and required_categories:
        req_cats = [c.strip().lower() for c in required_categories if isinstance(c, str) and c.strip()]
    else:
        req_cats = list(_REQUIRED_CATEGORIES_BY_SITE_TYPE.get(resolved_site_type, _REQUIRED_CATEGORIES_BY_SITE_TYPE["general"]))

    raw_compiled: list[dict[str, str]] = []
    origin_by_fp: dict[str, str] = {}
    skipped_answers = 0

    for pair in (qa_pairs or []):
        if not isinstance(pair, dict):
            skipped_answers += 1
            continue
        answer = _clean_text(pair.get("answer"), max_len=600)
        if answer.lower() in _SKIP_ANSWER_TOKENS or len(answer) < 8:
            skipped_answers += 1
            continue
        raw_cat = pair.get("category") or pair.get("evidence_category") or pair.get("type") or ""
        norm_type = sd.normalize_evidence_type(raw_cat) or sd.classify_evidence_text(answer)
        src = _clean_text(pair.get("source") or pair.get("source_url"), max_len=300) or default_interview_source
        raw_compiled.append({"type": norm_type, "statement": answer, "source": src})
        origin_by_fp[_item_fingerprint(norm_type, answer, src)] = "interview"

    for ext in (verified_extracted or []):
        if not isinstance(ext, dict):
            continue
        if ext.get("verified") is False:
            continue
        stmt = _clean_text(ext.get("statement") or ext.get("claim") or ext.get("text"), max_len=600)
        if not stmt:
            continue
        raw_cat = ext.get("type") or ext.get("category") or ""
        norm_type = sd.normalize_evidence_type(raw_cat) or sd.classify_evidence_text(stmt)
        src = _clean_text(ext.get("source") or ext.get("url"), max_len=300) or safe_site_url or default_interview_source
        raw_compiled.append({"type": norm_type, "statement": stmt, "source": src})
        fp = _item_fingerprint(norm_type, stmt, src)
        origin_by_fp.setdefault(fp, "extracted_verified")

    normalized = sd.normalize_first_party_evidence(raw_compiled, required_categories=req_cats)
    canonical_items: list[dict[str, str]] = list(normalized["canonical_items"])

    verified_items: list[dict[str, Any]] = []
    for rich in normalized["rich_items"]:
        fp = str(rich.get("fingerprint") or _item_fingerprint(rich["type"], rich["statement"], rich["source"]))
        verified_items.append(
            {
                "type": rich["type"],
                "category": _resolve_item_category(rich),
                "statement": rich["statement"],
                "source": rich["source"],
                "fingerprint": fp,
                "verified": True,
                "origin": origin_by_fp.get(fp, "verified"),
            }
        )

    evidence_count = len(canonical_items)
    norm_req_cats = list(normalized["required_categories"])
    covered_categories, missing_categories, coverage_ratio = _resolve_covered_and_missing(
        normalized, norm_req_cats
    )
    all_sourced = all(bool(item.get("statement")) and bool(item.get("source")) for item in canonical_items)
    l4_904_ready = (
        evidence_count >= DEFAULT_MIN_EVIDENCE_FOR_L4_904
        and len(covered_categories) >= DEFAULT_MIN_CATEGORIES_FOR_L4_904
        and all_sourced
    )

    canonical_bytes = json.dumps(
        canonical_items,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    digest = hashlib.sha256(canonical_bytes).hexdigest()

    return {
        "schema_version": SCHEMA_VERSION,
        "site_url": safe_site_url,
        "domain": domain,
        "site_type": resolved_site_type,
        "first_party_evidence": canonical_items,
        "verified_items": verified_items,
        "normalization": normalized,
        "l4_904_ready": l4_904_ready,
        "evidence_count": evidence_count,
        "covered_categories": covered_categories,
        "required_categories": norm_req_cats,
        "missing_categories": missing_categories,
        "coverage_ratio": coverage_ratio,
        "skipped_answers_count": skipped_answers,
        "sha256": digest,
        "compiled_at_utc": _utc_now_iso(),
    }
