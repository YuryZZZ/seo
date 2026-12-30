#!/usr/bin/env python3
"""Deterministic L4-904 & L6-501/L6-502 Evidence Sufficiency & Grounding Gate (TASK-269).

Stdlib-only, zero-GCP, zero-network evaluator that prevents
`L4-904 = INSUFFICIENT_EVIDENCE` and `L6-501 = FAIL / 69.9 BELOW_BAR` by:

  1. Validating first-party evidence sufficiency (>= 3 distinct verified items
     with concrete `statement` and `source`, plus category diversity for `site_type`).
  2. When `draft_text` is supplied, verifying grounding overlap between supplied
     first-party evidence and `L4-904` prose while flagging placeholder markers
     (`TODO`, `[INSERT`, `INSUFFICIENT_EVIDENCE`, etc.) and unsourced quantitative
     or award claims.
  3. Emitting deterministic verdicts:
       - `l4_904_status`: "PASS" | "INSUFFICIENT_EVIDENCE"
       - `l6_501_status`: "PASS" | "FAIL"
       - `l6_501_score`:  0.0..100.0 (capped <= 69.9 when L4-904 fails)
       - `l6_502_status`: "READY_FOR_HUMAN_REVIEW" | "BLOCKED" (NEVER "PUBLISHED")
       - `actionable_gaps`: missing priority categories + exact AI interview prompts

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
from typing import Any, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import site_discovery  # type: ignore[import-not-found]

SCHEMA_VERSION = "l4_904_evidence_gate_v1"
MIN_VERIFIED_EVIDENCE_COUNT = 3
MIN_CATEGORY_DIVERSITY = 2
MIN_STATEMENT_CHARS = 8
L6_501_PASS_THRESHOLD = 75.0
L6_501_BLOCKED_CAP = 69.9

SITE_TYPE_PRIORITY_CATEGORIES: dict[str, tuple[str, ...]] = {
    "local_service": ("credential", "testimonial", "measurement", "pricing", "process", "policy", "case_study", "team"),
    "b2b_saas": ("measurement", "case_study", "product", "credential", "policy", "testimonial", "pricing", "process"),
    "professional_services": ("credential", "case_study", "process", "testimonial", "policy", "pricing", "team", "measurement"),
    "ecommerce": ("product", "shipping", "testimonial", "pricing", "policy", "measurement", "case_study"),
    "editorial_media": ("research", "measurement", "team", "policy", "case_study", "process"),
    "general": ("measurement", "case_study", "credential", "testimonial", "policy", "pricing", "process", "product"),
}

_INVALID_SOURCE_VALUES: frozenset[str] = frozenset(
    {
        "",
        "none",
        "null",
        "n/a",
        "na",
        "unknown",
        "tbd",
        "todo",
        "unspecified",
        "placeholder",
        "internal",
        "-",
    }
)

_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("INSUFFICIENT_EVIDENCE", re.compile(r"\bINSUFFICIENT_EVIDENCE\b", re.IGNORECASE)),
    ("TODO", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("FIXME", re.compile(r"\bFIXME\b", re.IGNORECASE)),
    ("HOLD_DRAFT", re.compile(r"\bHOLD\s+DRAFT\b", re.IGNORECASE)),
    ("DO_NOT_PUBLISH", re.compile(r"\bDO\s+NOT\s+PUBLISH\b", re.IGNORECASE)),
    ("LOREM_IPSUM", re.compile(r"\bLOREM\s+IPSUM\b", re.IGNORECASE)),
    ("BRACKET_INSERT", re.compile(r"\[(?:INSERT|PLACEHOLDER|ADD\s+|YOUR\s+|VERIFY|CITATION\s+NEEDED)[^\]]*\]?", re.IGNORECASE)),
    ("UNFILLED_MUSTACHE", re.compile(r"\{\{[^{}]{1,80}\}\}")),
)

_UNGROUNDED_STAT_PATTERN = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*%|\b\d+(?:\.\d+)?x\s+(?:faster|more|higher|lower|roi|growth|increase|reduction)\b|"
    r"\b(?:ranked\s+#1|#1\s+(?:in|rated|provider|agency|platform)|award[- ]winning|"
    r"industry[- ]leading|100%\s+(?:guaranteed|satisfaction)|99\.9\d*%\s+uptime)\b)",
    re.IGNORECASE,
)

_NUMERIC_ANCHOR_RE = re.compile(
    r"(?:[£$€]\s?\d[\d,]*(?:\.\d+)?|\b\d+(?:\.\d+)?\s*(?:%|percent|ms|s|sec|mins?|hours?|hrs?|days?|weeks?|months?|years?|yrs?|x|k|m|gb|mb|kw|kwh|stars?)\b|\b(?:iso\s*\d+|soc\s*2(?:\s*type\s*i{1,2})?|jct|nec4?|hgcr?a\s*1996|gdpr|niceic|gas\s*safe)\b)",
    re.IGNORECASE,
)

_WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{3,}")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "that", "this", "with", "from", "have", "been", "were", "will", "would",
        "could", "should", "their", "there", "these", "those", "about", "after",
        "before", "other", "which", "where", "when", "what", "into", "over",
        "under", "between", "through", "during", "across", "within", "without",
        "every", "more", "most", "some", "such", "than", "then", "they", "them",
        "very", "also", "only", "just", "well", "many", "much", "each", "both",
        "your", "our", "company", "business", "service", "services", "client",
        "clients", "customer", "customers", "team", "work", "page", "site",
    }
)


class EvidenceGateInputError(ValueError):
    """Raised when CLI paths or JSON inputs are unsafe or unreadable."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _has_traversal_segment(raw_path: str) -> bool:
    posix_parts = PurePosixPath(raw_path.replace("\\", "/")).parts
    win_parts = PureWindowsPath(raw_path).parts
    return any(part == ".." for part in posix_parts) or any(part == ".." for part in win_parts)


def _validate_file_path(raw: str | Path, label: str) -> Path:
    if isinstance(raw, Path):
        raw_str = str(raw)
    elif isinstance(raw, str):
        raw_str = raw
    else:
        raise EvidenceGateInputError(f"{label} must be a path string.")

    if not raw_str or not raw_str.strip():
        raise EvidenceGateInputError(f"{label} must not be empty.")
    if "\x00" in raw_str or _has_control_or_null(raw_str):
        raise EvidenceGateInputError(f"{label} contains forbidden null or control characters.")
    if _has_traversal_segment(raw_str):
        raise EvidenceGateInputError(f"{label} contains forbidden path traversal ('..').")

    try:
        resolved = Path(raw_str).expanduser().resolve()
    except (OSError, ValueError) as exc:
        raise EvidenceGateInputError(f"Invalid {label}: {exc}") from exc

    if not resolved.is_file():
        raise EvidenceGateInputError(f"{label} not found: {resolved.name}")
    return resolved


def _normalize_site_type(site_type: Any) -> str:
    if isinstance(site_type, str):
        cleaned = site_type.strip().lower()
        if cleaned in SITE_TYPE_PRIORITY_CATEGORIES:
            return cleaned
    return "general"


def _interview_prompt_for(site_type: str, category: str) -> str:
    q_map = getattr(site_discovery, "_SITE_TYPE_QUESTIONS", {})
    for st in (site_type, "general"):
        for cat, prompt in q_map.get(st, ()):
            if cat == category:
                return str(prompt)
    return (
        f"Provide a verifiable first-party {category.replace('_', ' ')} proof point "
        f"(concrete statement plus attributable source URL, document, or platform)."
    )


def _extract_raw_field(item: dict[str, Any], keys: Sequence[str]) -> str:
    for key in keys:
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _has_placeholder(text: str) -> list[str]:
    found: list[str] = []
    for label, pattern in _PLACEHOLDER_PATTERNS:
        if pattern.search(text):
            found.append(label)
    return found


def _extract_anchors_and_tokens(statement: str, source: str) -> tuple[list[str], set[str], list[str]]:
    numeric_anchors = [
        re.sub(r"\s+", " ", m.group(0).strip().lower())
        for m in _NUMERIC_ANCHOR_RE.finditer(statement)
    ]
    tokens = {
        tok.lower()
        for tok in _WORD_TOKEN_RE.findall(statement)
        if tok.lower() not in _STOPWORDS
    }
    source_tokens: list[str] = []
    clean_src = source.strip().lower()
    if clean_src:
        source_tokens.append(clean_src)
        # Extract hostname or path stem tokens without unguarded urlparse
        stripped_scheme = re.sub(r"^https?://", "", clean_src)
        host_part = stripped_scheme.split("/", 1)[0].split(":", 1)[0]
        if host_part and "." in host_part:
            source_tokens.append(host_part)
        for tok in _WORD_TOKEN_RE.findall(stripped_scheme):
            if tok not in ("http", "https", "www", "html", "com", "org", "net", "co"):
                source_tokens.append(tok)
    return numeric_anchors, tokens, sorted(set(source_tokens))


def _check_item_grounded_in_draft(item: dict[str, Any], draft_lower: str, draft_tokens: set[str]) -> dict[str, Any]:
    statement = item["statement"]
    source = item["source"]
    numeric_anchors, stmt_tokens, source_tokens = _extract_anchors_and_tokens(statement, source)

    matched_anchors = [a for a in numeric_anchors if a in draft_lower]
    matched_tokens = sorted(stmt_tokens & draft_tokens)
    matched_sources = [s for s in source_tokens if len(s) >= 4 and s in draft_lower]

    token_ratio = (len(matched_tokens) / len(stmt_tokens)) if stmt_tokens else 0.0
    # Grounded when:
    #  - Exact substring of statement appears, OR
    #  - At least 1 numeric/standard anchor matches AND (>=1 content token or source matches), OR
    #  - Source matches AND >= 2 distinctive content tokens match, OR
    #  - >= 3 distinctive content tokens match (and >= 35% of statement tokens)
    grounded = (
        statement.lower() in draft_lower
        or (len(matched_anchors) >= 1 and (len(matched_tokens) >= 1 or len(matched_sources) >= 1))
        or (len(matched_sources) >= 1 and len(matched_tokens) >= 2)
        or (len(matched_tokens) >= 3 and token_ratio >= 0.35)
    )
    return {
        "evidence_id": item["evidence_id"],
        "category": item["category"],
        "grounded": grounded,
        "matched_anchors": matched_anchors,
        "matched_token_count": len(matched_tokens),
        "token_overlap_ratio": round(token_ratio, 3),
        "matched_source": bool(matched_sources),
    }


def _find_ungrounded_claims_in_draft(draft_text: str, verified_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flag quantitative/award claims in draft prose that have no match in verified evidence."""
    evidence_corpus_lower = " \n ".join(
        f"{item['statement']} {item['source']}".lower() for item in verified_items
    )
    evidence_anchors: set[str] = set()
    for item in verified_items:
        for m in _NUMERIC_ANCHOR_RE.finditer(item["statement"]):
            evidence_anchors.add(re.sub(r"\s+", " ", m.group(0).strip().lower()))

    flags: list[dict[str, Any]] = []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", draft_text) if s.strip()]
    for sentence in sentences:
        matches = list(_UNGROUNDED_STAT_PATTERN.finditer(sentence))
        if not matches:
            continue
        for match in matches:
            claim_token = re.sub(r"\s+", " ", match.group(0).strip().lower())
            # Considered grounded if the exact claim token (or normalized numeric anchor) appears in verified evidence
            if claim_token in evidence_corpus_lower or claim_token in evidence_anchors:
                continue
            # Also allow matching the bare number+unit prefix (e.g. "42%" inside "42% faster")
            num_m = _NUMERIC_ANCHOR_RE.search(claim_token)
            if num_m and re.sub(r"\s+", " ", num_m.group(0).strip().lower()) in evidence_anchors:
                continue
            flags.append(
                {
                    "claim": match.group(0).strip(),
                    "excerpt": sentence[:180],
                    "reason": "Quantitative or superlative/award claim is not backed by any verified first-party evidence item.",
                }
            )
    return flags


def _normalize_and_validate_evidence(
    first_party_evidence: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate, classify, and deduplicate raw first-party evidence items."""
    if first_party_evidence is None:
        raw_items: list[Any] = []
    elif isinstance(first_party_evidence, dict):
        # Unwrap common wrapper keys (e.g. {"first_party_evidence": [...]})
        unwrapped: list[Any] | None = None
        for key in ("first_party_evidence", "evidence", "items", "entries", "records"):
            val = first_party_evidence.get(key)
            if isinstance(val, list):
                unwrapped = val
                break
        raw_items = unwrapped if unwrapped is not None else [first_party_evidence]
    elif isinstance(first_party_evidence, (list, tuple)):
        raw_items = list(first_party_evidence)
    else:
        return [], [{"index": 0, "reason": "invalid_container", "detail": f"Expected list of evidence dicts, got {type(first_party_evidence).__name__}."}]

    verified: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_fingerprints: set[tuple[str, str]] = set()

    for idx, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            rejected.append({"index": idx, "reason": "non_dict", "detail": "Evidence entry must be a JSON object."})
            continue

        if raw.get("verified") is False:
            rejected.append({"index": idx, "reason": "unverified", "detail": "Evidence item explicitly marked verified=false."})
            continue

        statement = _extract_raw_field(raw, ("statement", "claim", "fact", "text", "detail", "description", "summary", "content"))
        source = _extract_raw_field(raw, ("source", "source_url", "url", "citation", "reference", "source_name", "report", "link"))

        if len(statement) < MIN_STATEMENT_CHARS:
            rejected.append(
                {
                    "index": idx,
                    "reason": "missing_statement",
                    "detail": f"Evidence statement is empty or shorter than {MIN_STATEMENT_CHARS} characters.",
                }
            )
            continue

        stmt_placeholders = _has_placeholder(statement)
        if stmt_placeholders:
            rejected.append(
                {
                    "index": idx,
                    "reason": "placeholder_statement",
                    "detail": f"Evidence statement contains placeholder marker(s): {', '.join(stmt_placeholders)}.",
                }
            )
            continue

        if source.lower() in _INVALID_SOURCE_VALUES or _has_placeholder(source):
            rejected.append(
                {
                    "index": idx,
                    "reason": "missing_source",
                    "detail": "Evidence item must provide a concrete, non-placeholder source.",
                }
            )
            continue

        norm_fp = (re.sub(r"\s+", " ", statement.lower()), re.sub(r"\s+", " ", source.lower()))
        if norm_fp in seen_fingerprints:
            rejected.append(
                {
                    "index": idx,
                    "reason": "duplicate",
                    "detail": "Duplicate evidence statement + source ignored.",
                }
            )
            continue
        seen_fingerprints.add(norm_fp)

        raw_cat = _extract_raw_field(raw, ("category", "type", "kind", "evidence_type"))
        norm_cat = site_discovery.normalize_evidence_type(raw_cat) if raw_cat else ""
        if norm_cat not in site_discovery.EVIDENCE_CATEGORIES:
            norm_cat = site_discovery.classify_evidence_text(statement)

        ev_id = str(raw.get("evidence_id") or "").strip()
        if not ev_id:
            digest = hashlib.sha256(f"{norm_fp[0]}|{norm_fp[1]}".encode("utf-8")).hexdigest()[:12]
            ev_id = f"ev_{digest}"

        verified.append(
            {
                "evidence_id": ev_id,
                "statement": statement,
                "source": source,
                "category": norm_cat,
                "verified": True,
            }
        )

    return verified, rejected


def evaluate_evidence_readiness(
    first_party_evidence: list[dict[str, Any]] | Any,
    site_type: str = "general",
    draft_text: str = "",
) -> dict[str, Any]:
    """Deterministically evaluate L4-904 evidence sufficiency and L6-501/L6-502 grounding readiness."""
    clean_site_type = _normalize_site_type(site_type)
    priority_categories = SITE_TYPE_PRIORITY_CATEGORIES[clean_site_type]

    verified_items, rejected_items = _normalize_and_validate_evidence(first_party_evidence)
    verified_count = len(verified_items)

    category_counts: dict[str, int] = {}
    for item in verified_items:
        cat = item["category"]
        category_counts[cat] = category_counts.get(cat, 0) + 1

    distinct_categories = sorted(category_counts.keys())
    meaningful_categories = [c for c in distinct_categories if c != "other"]
    diversity_count = len(meaningful_categories) if meaningful_categories else len(distinct_categories)

    priority_hits = [c for c in priority_categories if c in category_counts]
    missing_priority = [c for c in priority_categories if c not in category_counts]

    # 1. Evidence count score (0..35)
    if verified_count >= MIN_VERIFIED_EVIDENCE_COUNT:
        count_score = 35.0
    elif verified_count == 2:
        count_score = 24.0
    elif verified_count == 1:
        count_score = 12.0
    else:
        count_score = 0.0

    # 2. Category diversity score (0..25)
    if diversity_count >= 3 or (diversity_count >= 2 and len(priority_hits) >= 2):
        diversity_score = 25.0
    elif diversity_count == 2:
        diversity_score = 20.0
    elif diversity_count == 1:
        diversity_score = 10.0
    else:
        diversity_score = 0.0

    # 3. Source attribution score (0..15)
    missing_source_rejects = [r for r in rejected_items if r["reason"] == "missing_source"]
    if verified_count == 0:
        attribution_score = 0.0
    else:
        total_attributed_attempts = verified_count + len(missing_source_rejects)
        attribution_score = round(15.0 * (verified_count / max(1, total_attributed_attempts)), 2)

    # 4. Draft prose grounding & cleanliness check (0..25)
    has_draft = isinstance(draft_text, str) and bool(draft_text.strip())
    placeholder_flags: list[str] = []
    ungrounded_claim_flags: list[dict[str, Any]] = []
    grounding_details: list[dict[str, Any]] = []
    grounded_count = 0
    grounding_ratio = 0.0
    uncited_ids: list[str] = []

    if has_draft:
        placeholder_flags = _has_placeholder(draft_text)
        ungrounded_claim_flags = _find_ungrounded_claims_in_draft(draft_text, verified_items)
        draft_lower = draft_text.lower()
        draft_tokens = {
            tok.lower()
            for tok in _WORD_TOKEN_RE.findall(draft_text)
            if tok.lower() not in _STOPWORDS
        }
        for item in verified_items:
            detail = _check_item_grounded_in_draft(item, draft_lower, draft_tokens)
            grounding_details.append(detail)
            if detail["grounded"]:
                grounded_count += 1
            else:
                uncited_ids.append(item["evidence_id"])

        target_grounded = min(MIN_VERIFIED_EVIDENCE_COUNT, verified_count)
        grounding_ratio = round(grounded_count / verified_count, 3) if verified_count else 0.0
        overlap_score = (
            15.0 * min(1.0, grounded_count / target_grounded) if target_grounded > 0 else 0.0
        )
        cleanliness_score = 0.0 if placeholder_flags else max(0.0, 10.0 - 4.0 * len(ungrounded_claim_flags))
        draft_score = round(overlap_score + cleanliness_score, 2)
    else:
        # Pre-generation readiness mode: score scales with verified evidence sufficiency
        if verified_count >= MIN_VERIFIED_EVIDENCE_COUNT and diversity_count >= MIN_CATEGORY_DIVERSITY:
            draft_score = 25.0
        elif verified_count > 0:
            draft_score = round(15.0 * min(1.0, verified_count / MIN_VERIFIED_EVIDENCE_COUNT), 2)
        else:
            draft_score = 0.0

    count_ok = verified_count >= MIN_VERIFIED_EVIDENCE_COUNT
    diversity_ok = diversity_count >= MIN_CATEGORY_DIVERSITY
    if has_draft:
        min_required_grounded = min(2, verified_count) if verified_count > 0 else 1
        grounding_ok = (
            grounded_count >= min_required_grounded
            and len(placeholder_flags) == 0
            and len(ungrounded_claim_flags) == 0
        )
    else:
        grounding_ok = True

    l4_904_passed = bool(count_ok and diversity_ok and grounding_ok)
    l4_904_status = "PASS" if l4_904_passed else "INSUFFICIENT_EVIDENCE"

    raw_score = round(min(100.0, max(0.0, count_score + diversity_score + attribution_score + draft_score)), 1)
    l6_501_score = raw_score if l4_904_passed else min(raw_score, L6_501_BLOCKED_CAP)
    l6_501_passed = bool(l4_904_passed and l6_501_score >= L6_501_PASS_THRESHOLD)
    l6_501_status = "PASS" if l6_501_passed else "FAIL"
    # L6-502 NEVER auto-publishes; it only transitions between BLOCKED and READY_FOR_HUMAN_REVIEW.
    l6_502_status = "READY_FOR_HUMAN_REVIEW" if (l4_904_passed and l6_501_passed) else "BLOCKED"

    # Build actionable_gaps to feed directly back into the AI interview
    actionable_gaps: list[dict[str, Any]] = []
    if not count_ok:
        shortfall = MIN_VERIFIED_EVIDENCE_COUNT - verified_count
        top_missing_cat = missing_priority[0] if missing_priority else "case_study"
        actionable_gaps.append(
            {
                "gap_type": "insufficient_evidence_count",
                "category": top_missing_cat,
                "reason": (
                    f"Only {verified_count}/{MIN_VERIFIED_EVIDENCE_COUNT} distinct verified first-party "
                    f"evidence items supplied ({shortfall} more required to clear L4-904)."
                ),
                "interview_prompt": _interview_prompt_for(clean_site_type, top_missing_cat),
            }
        )

    if not diversity_ok:
        needed_cats = [c for c in missing_priority[:3]]
        for cat in needed_cats[:2]:
            actionable_gaps.append(
                {
                    "gap_type": "missing_category_diversity",
                    "category": cat,
                    "reason": (
                        f"Site type '{clean_site_type}' requires >= {MIN_CATEGORY_DIVERSITY} distinct "
                        f"evidence categories (currently {diversity_count}); missing priority category '{cat}'."
                    ),
                    "interview_prompt": _interview_prompt_for(clean_site_type, cat),
                }
            )
    elif len(priority_hits) < 2 and missing_priority:
        cat = missing_priority[0]
        actionable_gaps.append(
            {
                "gap_type": "recommended_priority_category",
                "category": cat,
                "reason": f"Adding verified '{cat}' evidence will strengthen E-E-A-T for '{clean_site_type}'.",
                "interview_prompt": _interview_prompt_for(clean_site_type, cat),
            }
        )

    if missing_source_rejects:
        actionable_gaps.append(
            {
                "gap_type": "missing_source_attribution",
                "category": "attribution",
                "reason": f"{len(missing_source_rejects)} evidence item(s) rejected for missing concrete source attribution.",
                "interview_prompt": "For each supplied proof point, provide the exact verifiable source URL, document title, certification ID, or review platform.",
            }
        )

    if placeholder_flags:
        actionable_gaps.append(
            {
                "gap_type": "draft_placeholder_markers",
                "category": "grounding",
                "reason": f"Draft contains unresolved placeholder marker(s): {', '.join(placeholder_flags)}.",
                "interview_prompt": "Replace every placeholder or INSUFFICIENT_EVIDENCE marker with verified first-party proof from the evidence vault.",
            }
        )

    if has_draft and verified_count > 0 and grounded_count < min(2, verified_count):
        actionable_gaps.append(
            {
                "gap_type": "low_draft_grounding_overlap",
                "category": "grounding",
                "reason": (
                    f"Only {grounded_count}/{verified_count} verified evidence items are referenced in L4-904 prose "
                    f"(uncited: {', '.join(uncited_ids[:5])})."
                ),
                "interview_prompt": "Weave the verified first-party proof points and their concrete sources directly into the L4-904 proof section.",
            }
        )

    for claim_flag in ungrounded_claim_flags[:5]:
        actionable_gaps.append(
            {
                "gap_type": "ungrounded_claim",
                "category": "measurement",
                "reason": f"Unsourced claim '{claim_flag['claim']}' in draft prose is not backed by verified first-party evidence.",
                "interview_prompt": (
                    f"Either supply a verifiable first-party source backing '{claim_flag['claim']}', "
                    f"or remove the unsupported claim from the draft."
                ),
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "evaluated_at_utc": _utc_now_iso(),
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "site_type": clean_site_type,
        "l4_904_status": l4_904_status,
        "l6_501_status": l6_501_status,
        "l6_501_score": l6_501_score,
        "l6_501_pass_threshold": L6_501_PASS_THRESHOLD,
        "l6_502_status": l6_502_status,
        "evidence_summary": {
            "verified_count": verified_count,
            "min_required_count": MIN_VERIFIED_EVIDENCE_COUNT,
            "rejected_count": len(rejected_items),
            "distinct_categories": distinct_categories,
            "diversity_count": diversity_count,
            "min_required_diversity": MIN_CATEGORY_DIVERSITY,
            "category_counts": category_counts,
            "priority_categories_covered": priority_hits,
            "missing_priority_categories": missing_priority[:4],
        },
        "draft_grounding": {
            "evaluated": has_draft,
            "grounded_evidence_count": grounded_count,
            "grounding_ratio": grounding_ratio,
            "uncited_evidence_ids": uncited_ids,
            "placeholder_flags": placeholder_flags,
            "ungrounded_claim_flags": ungrounded_claim_flags,
            "per_item": grounding_details,
        },
        "score_breakdown": {
            "evidence_count_score": count_score,
            "category_diversity_score": diversity_score,
            "source_attribution_score": attribution_score,
            "draft_grounding_score": draft_score,
        },
        "rejected_items": rejected_items,
        "actionable_gaps": actionable_gaps,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="l4_904_evidence_gate.py",
        description="Deterministic offline L4-904 & L6-501/L6-502 evidence sufficiency & grounding gate.",
    )
    parser.add_argument("--evidence-file", required=True, help="Path to JSON file containing first-party evidence list or object.")
    parser.add_argument("--site-type", default="general", help="Site type (local_service, b2b_saas, professional_services, ecommerce, editorial_media, general).")
    parser.add_argument("--draft-file", default=None, help="Optional path to L4-904 / article draft Markdown/text file.")
    parser.add_argument("--json", dest="json_output", action="store_true", help="Emit strict RFC-8259 JSON report.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        ev_path = _validate_file_path(args.evidence_file, "--evidence-file")
        try:
            raw_ev = json.loads(ev_path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite_constant)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise EvidenceGateInputError(f"Invalid strict JSON in --evidence-file: {exc}") from exc

        draft_text = ""
        if args.draft_file:
            draft_path = _validate_file_path(args.draft_file, "--draft-file")
            try:
                draft_text = draft_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise EvidenceGateInputError(f"Could not read --draft-file: {exc}") from exc
    except EvidenceGateInputError as exc:
        err = {
            "schema_version": SCHEMA_VERSION,
            "status": "error",
            "ok": False,
            "zero_gcp": True,
            "error": str(exc),
        }
        if args.json_output:
            print(json.dumps(err, indent=2, ensure_ascii=False, allow_nan=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    report = evaluate_evidence_readiness(
        raw_ev,
        site_type=args.site_type,
        draft_text=draft_text,
    )
    if args.json_output:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(
            f"[L4-904={report['l4_904_status']}] [L6-501={report['l6_501_status']} ({report['l6_501_score']}/100)] "
            f"[L6-502={report['l6_502_status']}] verified={report['evidence_summary']['verified_count']} "
            f"gaps={len(report['actionable_gaps'])}"
        )

    return 0 if report["l6_502_status"] == "READY_FOR_HUMAN_REVIEW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
