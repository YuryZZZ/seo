"""Extract article sections, enforce 10 deep SEO FAQs, and deterministically fix off-by-one anchors."""
from __future__ import annotations

import re
from typing import Any

from .text_hygiene import normalize_acronym_casing

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "that", "with", "this", "from", "are", "was", "were", "will", "would",
        "could", "should", "have", "has", "had", "not", "but", "what", "when", "where", "which",
        "who", "how", "why", "can", "does", "did", "you", "your", "our", "they", "their", "them",
        "into", "over", "under", "about", "after", "before", "between", "during", "without", "within",
        "more", "most", "some", "any", "each", "only", "also", "than", "then", "there", "here", "such",
        "been", "being", "may", "might", "must", "shall", "its", "it", "is", "in", "on", "of", "to",
        "at", "by", "as", "an", "or", "if", "so", "no", "yes", "do", "we", "he", "she", "be", "up",
    }
)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_TRAILING_GROUNDED_FOOTER_RE = re.compile(
    r"(?:^|(?<=[.!?])\s+|\n+|\s+(?=\(\s*Grounded\b))\s*[\*_(\[]*\s*Grounded\s+in\s+(?:\[)?Part\s*0?[1-6]\b[^\n]*$",
    re.IGNORECASE,
)
_LEAKED_FIELD_ID_RE = re.compile(r"\bL[1-7]-(?:\d{3}|90X)\b")
_META_SEO_FAQS_RE = re.compile(r"\bSEO\s+FAQs\b", re.IGNORECASE)


class SlugRegistry:
    """GFM-compatible unique heading anchor generator."""

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def make(self, text: str) -> str:
        plain = re.sub(r"[*_`]", "", str(text or "")).lower()
        plain = re.sub(r"[^\w\s\-]", "", plain)
        base = re.sub(r"\s+", "-", plain.strip()) or "section"
        n = self._seen.get(base, 0)
        self._seen[base] = n + 1
        return base if n == 0 else f"{base}-{n}"


def _tokens(text: str) -> list[str]:
    clean = re.sub(r"[*_`#\[\]()]", " ", str(text or "")).lower()
    return [t for t in re.findall(r"[a-z0-9]+", clean) if t not in _STOPWORDS and (len(t) >= 3 or t.isdigit())]


def _bigrams(tokens: list[str]) -> set[tuple[str, str]]:
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def extract_article_sections(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return flat list of heading/anchor slices across normalized Parts 01-06."""
    slices: list[dict[str, Any]] = []
    for p in parts:
        lines = str(p.get("body_md") or "").replace("\r\n", "\n").split("\n")
        headings = list(p.get("headings") or [])
        h_idxs: list[int] = []
        in_fence = False
        for i, ln in enumerate(lines):
            if ln.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if not in_fence and _HEADING_RE.match(ln.strip()) and not ln.lstrip().startswith(">"):
                h_idxs.append(i)
        for k, (lvl, htext, hid) in enumerate(headings):
            if k >= len(h_idxs):
                break
            start = h_idxs[k]
            end = h_idxs[k + 1] if k + 1 < len(h_idxs) else len(lines)
            slices.append(
                {
                    "part_n": int(p["n"]),
                    "field_id": str(p["field_id"]),
                    "level": int(lvl),
                    "is_wrapper": k == 0,
                    "heading": str(htext),
                    "anchor_id": str(hid),
                    "text": "\n".join(lines[start:end]),
                }
            )
    return slices


def format_part_heading_map(parts: list[dict[str, Any]]) -> str:
    """Compact exact Part->Headings reference injected into the FAQ authoring prompts."""
    lines: list[str] = []
    for p in parts:
        hs = [ht for _lvl, ht, _hid in (p.get("headings") or [])]
        lines.append(f"{p['field_id']} (Part {int(p['n']):02d}): " + "; ".join(hs[:8]))
    return "\n".join(lines)


def reground_deep_faqs(faq_items: list[dict[str, Any]], parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministically re-ground every FAQ to the true Part XX and exact clickable #anchor."""
    if not faq_items or not parts:
        return faq_items
    slices = extract_article_sections(parts)
    by_part: dict[int, list[dict[str, Any]]] = {}
    part_toks: dict[int, list[str]] = {}
    part_head_toks: dict[int, set[str]] = {}
    for p in parts:
        pn = int(p["n"])
        by_part[pn] = [sl for sl in slices if sl["part_n"] == pn]
        part_toks[pn] = _tokens(str(p.get("body_md") or ""))
        part_head_toks[pn] = set(_tokens(" ".join(ht for _l, ht, _h in p.get("headings", []))))

    all_toks = {t for ts in part_toks.values() for t in ts}
    doc_n = max(1, len(parts))
    idf = {
        t: 1.0 + max(0.0, (doc_n - sum(1 for ts in part_toks.values() if t in ts)) / doc_n) * 2.0
        for t in all_toks
    }
    part_by_n = {int(p["n"]): p for p in parts}

    out: list[dict[str, Any]] = []
    for raw_it in faq_items:
        it = dict(raw_it)
        q_txt = normalize_acronym_casing(str(it.get("question") or "").strip())
        a_txt = normalize_acronym_casing(str(it.get("answer") or "").strip())
        while True:
            stripped_a = _TRAILING_GROUNDED_FOOTER_RE.sub("", a_txt).strip()
            if stripped_a == a_txt:
                break
            a_txt = stripped_a
        it["question"] = q_txt
        it["answer"] = a_txt
        q_list = _tokens(q_txt)
        a_list = _tokens(a_txt)
        q_set, a_set, q_bg = set(q_list), set(a_list), _bigrams(q_list)

        m_claim = re.search(r"(?:L4-90|part\s*0?)([1-6])", str(it.get("grounded_in") or ""), re.I)
        claimed_n = int(m_claim.group(1)) if m_claim else 0

        scores: dict[int, float] = {}
        for pn, ts in part_toks.items():
            t_set = set(ts)
            scores[pn] = (
                sum(idf.get(t, 1.0) * (1.8 if t in q_set else 0.7) for t in (q_set | a_set) & t_set)
                + len(q_bg & _bigrams(ts)) * 2.5
                + len(q_set & part_head_toks[pn]) * 3.0
            )
        best_n = max(scores, key=lambda pn: scores[pn])
        chosen_n = best_n
        if claimed_n in scores and best_n != claimed_n:
            # Override off-by-one or wrong LLM part label whenever another part clearly matches better
            if scores[best_n] < max(scores[claimed_n] * 1.12, scores[claimed_n] + 0.4):
                chosen_n = claimed_n

        p_match = part_by_n[chosen_n]
        sub_slices = by_part.get(chosen_n) or []
        best_sl = sub_slices[0] if sub_slices else None
        best_sc = -1.0
        for sl in sub_slices:
            st = _tokens(sl["text"])
            s_set = set(st)
            sh_set = set(_tokens(sl["heading"]))
            bonus = 0.0 if (sl["is_wrapper"] and len(sub_slices) > 1) else 0.3
            sc = (
                sum(idf.get(t, 1.0) * (1.8 if t in q_set else 0.7) for t in (q_set | a_set) & s_set)
                + len(q_bg & _bigrams(st)) * 2.5
                + len(q_set & sh_set) * 3.5
                + bonus
            )
            if sc > best_sc:
                best_sc = sc
                best_sl = sl

        it["grounded_in"] = str(p_match["field_id"])
        it["grounded_label"] = f"Part {chosen_n:02d}"
        it["grounded_heading"] = str(best_sl["heading"]) if best_sl else str(p_match.get("title") or "")
        it["grounded_href"] = f"#{best_sl['anchor_id']}" if best_sl else ""
        it["original_grounded_in"] = str(raw_it.get("grounded_in") or "")
        it["regounded"] = bool(claimed_n and claimed_n != chosen_n)
        out.append(it)
    return out


def validate_deep_faqs(faq_items: list[dict[str, Any]], *, expected_count: int = 10) -> list[str]:
    """Ensure exactly 10 deep, unique, article-grounded SEO FAQs."""
    issues: list[str] = []
    if len(faq_items) != expected_count:
        issues.append(f"Expected {expected_count} deep FAQs, got {len(faq_items)}.")
    seen_q: set[str] = set()
    for idx, it in enumerate(faq_items, start=1):
        q = str(it.get("question") or "").strip()
        a = str(it.get("answer") or "").strip()
        qn = re.sub(r"[^a-z0-9]+", " ", q.lower()).strip()
        if qn in seen_q:
            issues.append(f"FAQ #{idx} duplicates an earlier question.")
        seen_q.add(qn)
        if len(a.split()) < 40:
            issues.append(f"FAQ #{idx} answer too shallow ({len(a.split())} words < 40).")
        if not it.get("grounded_href"):
            issues.append(f"FAQ #{idx} missing clickable grounded_href anchor.")
        leaked_ids = sorted(set(_LEAKED_FIELD_ID_RE.findall(f"{q}\n{a}")))
        if leaked_ids:
            issues.append(f"FAQ #{idx} leaks internal column ID(s): {leaked_ids}.")
        if _META_SEO_FAQS_RE.search(q) or _META_SEO_FAQS_RE.search(a):
            issues.append(f"FAQ #{idx} leaks internal 'SEO FAQs' meta-text.")
    return issues
