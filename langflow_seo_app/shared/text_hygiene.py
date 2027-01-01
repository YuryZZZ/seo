"""Acronym casing, L4 hygiene guards (duplication/leakage/orphan/rates), and rhythm metrics."""
from __future__ import annotations

import math
import re
from typing import Any

# NOTE: Intentionally omits "us" so the English pronoun "contact us" is never mangled to "contact US".
KNOWN_ACRONYMS: dict[str, str] = {
    "uk": "UK", "usa": "USA", "eu": "EU", "uae": "UAE",
    "jct": "JCT", "nec": "NEC", "nec3": "NEC3", "nec4": "NEC4", "hgcra": "HGCRA",
    "seo": "SEO", "geo": "GEO", "b2b": "B2B", "b2c": "B2C", "saas": "SaaS",
    "api": "API", "ssr": "SSR", "json-ld": "JSON-LD", "html": "HTML", "css": "CSS",
    "faq": "FAQ", "roi": "ROI", "sla": "SLA", "cta": "CTA", "gbp": "GBP",
    "vat": "VAT", "gdpr": "GDPR", "hipaa": "HIPAA", "iam": "IAM", "sql": "SQL",
    "crm": "CRM", "erp": "ERP", "pdf": "PDF", "rics": "RICS", "riba": "RIBA",
    "tcc": "TCC", "ai": "AI",
}
_ACRONYM_SKIP_RE = re.compile(r"(```[\s\S]*?```|`[^`]*`|\]\([^)]*\)|https?://\S+|<[^>]+>)")
_ACRONYM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9/.\-_])("
    + "|".join(re.escape(k) for k in sorted(KNOWN_ACRONYMS, key=len, reverse=True))
    + r")(?![A-Za-z0-9\-_])",
    re.IGNORECASE,
)

_PROCESS_LEAK_RE = re.compile(
    r"(?mi)^#{1,4}\s+(?:self[-\s]*verification\s+checklist|verification\s+checklist|"
    r"editorial\s+(?:checklist|notes)|quality\s+(?:checklist|audit\s+notes)|"
    r"audit\s+checklist|prompt\s+compliance|internal\s+qa)\b"
)
_TRANSITION_SENT_RE = re.compile(r"(?i)\b(?:the\s+next\s+section|in\s+the\s+next\s+section|the\s+following\s+section)\b")
_CURRENCY_OR_RATE_RE = re.compile(r"(?:[£$€]\s*\d[\d,]*(?:\.\d+)?|\b(?:per\s+hour|/hr|/hour|hourly\s+rate\s+of)\b)", re.I)
_AI_SLOP_PHRASES: tuple[str, ...] = (
    "delve into", "in today's fast-paced world", "tapestry of", "testament to",
    "game-changer", "it is important to note", "in conclusion", "ever-evolving landscape",
)
_PART_ORDER = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")


def normalize_acronym_casing(text: str) -> str:
    """Fix pure lowercase acronyms in prose without touching URLs, link targets, code, or HTML tags."""
    s = str(text or "")
    if not s:
        return s

    def _repl(m: re.Match[str]) -> str:
        tok = m.group(1)
        return KNOWN_ACRONYMS[tok.lower()] if tok == tok.lower() else tok

    chunks = _ACRONYM_SKIP_RE.split(s)
    for idx in range(0, len(chunks), 2):
        chunks[idx] = _ACRONYM_TOKEN_RE.sub(_repl, chunks[idx])
    return "".join(chunks)


def _extract_headings(md: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    in_fence = False
    for ln in md.splitlines():
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{2,3})\s+(.+?)\s*$", ln.strip())
        if m:
            out.append((len(m.group(1)), m.group(2).strip()))
    return out


def _norm_heading(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _extract_transition_sentences(block: str) -> list[str]:
    found: list[str] = []
    for raw_s in re.split(r"(?<=[.!?])\s+|\n{2,}", block):
        ns = re.sub(r"\s+", " ", raw_s).strip().lower()
        if len(ns) >= 40 and _TRANSITION_SENT_RE.search(ns):
            found.append(ns)
    return found


def check_l4_part_hygiene(
    part_id: str,
    text: str,
    prior_parts: dict[str, str],
    brief_text: str = "",
) -> list[str]:
    """Return concrete hygiene defects for an L4-901..L4-906 part (empty list means clean)."""
    if part_id not in _PART_ORDER or not text.strip():
        return []
    errors: list[str] = []
    m_leak = _PROCESS_LEAK_RE.search(text)
    if m_leak:
        errors.append(f"VAL_L4_PROCESS_LEAKAGE: Remove meta-process heading {m_leak.group(0).strip()!r}.")
    if part_id != "L4-901" and not text.lstrip().startswith("#"):
        errors.append(f"VAL_L4_ORPHAN_OPENING: Begin {part_id} immediately with a '##' heading.")

    # Intra-part duplicate or prefix-colliding headings
    heads = _extract_headings(text)
    for i in range(len(heads)):
        na = _norm_heading(heads[i][1])
        if not na:
            continue
        for j in range(i + 1, len(heads)):
            nb = _norm_heading(heads[j][1])
            if not nb:
                continue
            if na == nb or (min(len(na), len(nb)) >= 12 and (nb.startswith(na + " ") or na.startswith(nb + " "))):
                errors.append(
                    f"VAL_L4_INTRA_PART_HEADING_DUPLICATION: Duplicate/prefix-colliding headings "
                    f"({heads[i][1]!r} vs {heads[j][1]!r})."
                )
                break

    # Repeated or echoed transitional sentences
    cur_trans = _extract_transition_sentences(text)
    if cur_trans and len(cur_trans) > len(set(cur_trans)):
        errors.append(f"VAL_L4_TRANSITION_DUPLICATION: Repeated transitional sentence within {part_id}.")
    idx = _PART_ORDER.index(part_id)
    prior_trans: set[str] = set()
    for pfid in _PART_ORDER[:idx]:
        ptxt = str(prior_parts.get(pfid) or "")
        if ptxt.strip():
            prior_trans.update(_extract_transition_sentences(ptxt))
    if any(s in prior_trans for s in cur_trans):
        errors.append(f"VAL_L4_TRANSITION_DUPLICATION: Transitional sentence echoed from earlier part in {part_id}.")

    # Prior-part verbatim block or repeated H3 check
    if idx > 0:
        prev_fid = _PART_ORDER[idx - 1]
        prev_txt = str(prior_parts.get(prev_fid) or "")
        if prev_txt.strip():
            prev_norm = re.sub(r"\s+", " ", prev_txt).strip().lower()
            cur_norm = re.sub(r"\s+", " ", text).strip().lower()
            if len(prev_norm) >= 240 and prev_norm[:240] in cur_norm:
                errors.append(f"VAL_L4_PRIOR_PART_DUPLICATION: Copied opening text from {prev_fid}.")
            prev_h3 = {_norm_heading(h) for lvl, h in _extract_headings(prev_txt) if lvl == 3}
            cur_h3 = {_norm_heading(h) for lvl, h in heads if lvl == 3}
            dup_h3 = sorted((prev_h3 & cur_h3) - {""})
            if len(dup_h3) >= 2:
                errors.append(f"VAL_L4_PRIOR_PART_DUPLICATION: Repeated H3 headings from {prev_fid}: {dup_h3[:4]}.")

    # Quote-driven L4-904 must not invent currency or hourly rates when brief omits prices
    if part_id == "L4-904" and not re.search(r"[£$€]\s*\d", brief_text):
        if _CURRENCY_OR_RATE_RE.search(text):
            errors.append(
                "VAL_L4_INVENTED_CURRENCY_OR_RATE: Brief omits prices/rates; remove all invented currency "
                "amounts (£/$/€) and hourly rates from L4-904."
            )
    return errors


def compute_rhythm_metrics(parts: dict[str, str]) -> dict[str, Any]:
    """Deterministic L4-909 anti-chunking and rhythm metrics."""
    combined = "\n\n".join(str(parts.get(pid) or "") for pid in _PART_ORDER if parts.get(pid))
    sections = [s.strip() for s in re.split(r"(?m)^#{2,3}\s+.*$", combined) if s.strip()]
    single_sent = 0
    sent_lengths: list[int] = []
    for sec in sections:
        clean = re.sub(r"(?m)^\|.*\|$", " ", sec)
        sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", clean) if re.search(r"[A-Za-z0-9]", x)]
        if len(sents) <= 1:
            single_sent += 1
        sent_lengths.extend(len(x.split()) for x in sents)
    mean_len = sum(sent_lengths) / max(1, len(sent_lengths))
    var = sum((n - mean_len) ** 2 for n in sent_lengths) / max(1, len(sent_lengths))
    std_len = round(math.sqrt(var), 2)
    low = combined.lower()
    slop = [p for p in _AI_SLOP_PHRASES if p in low]
    ratio = round(single_sent / max(1, len(sections)), 3)
    return {
        "section_count": len(sections),
        "sentence_count": len(sent_lengths),
        "single_sentence_section_ratio": ratio,
        "sentence_len_std_words": std_len,
        "mean_sentence_words": round(mean_len, 2),
        "ai_slop_hits": slop,
        "status": "OK" if (not slop and std_len >= 4.0) else "WARN",
    }
