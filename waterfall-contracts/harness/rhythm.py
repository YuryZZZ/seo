"""Deterministic rhythm measurement for column L4-909 (execution: code).

Counts are made by code, never by a language model. Thresholds follow the spec:
single-sentence sections at most 20% of sections, and sentence-length standard
deviation at least 4.5 words. Parts that were not provided are skipped."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional

MAX_SINGLE_SENTENCE_RATIO = 0.20
MIN_SENTENCE_LEN_STD = 4.5
BANNED_PHRASES = ("delve into", "in today's fast-paced digital landscape", "game-changer",
                  "unlock the power of", "tapestry", "nestled")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+.*$", re.M)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*", re.U)


def _sentences(text: str) -> List[str]:
    out = []
    text = _HEADING.sub("", text)          # headings are not sentences
    for block in re.split(r"\n\s*\n", text):
        block = " ".join(line.strip() for line in block.splitlines() if line.strip())
        block = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", block)
        for s in _SENTENCE_END.split(block):
            if _WORD.search(s):
                out.append(s.strip())
    return out


def _sections(text: str) -> List[str]:
    parts = [p for p in _HEADING.split(text) if _WORD.search(p)]
    return parts or ([text] if _WORD.search(text) else [])


def measure(parts: Dict[str, Optional[str]]) -> Dict[str, Any]:
    """`parts` maps a part ref (e.g. "L4-901") to its markdown, or None/"" when not provided."""
    items, lengths, sections_total, single_total, skipped = [], [], 0, 0, []
    for ref in sorted(parts):
        text = parts[ref]
        if not isinstance(text, str) or not _WORD.search(text):
            skipped.append(ref)
            continue
        sentences = _sentences(text)
        sections = _sections(text)
        single = sum(1 for s in sections if len(_sentences(s)) == 1)
        lower = text.lower().replace("’", "'")
        items.append({"part_ref": ref, "word_count": len(_WORD.findall(text)), "sentence_count": len(sentences),
                      "single_sentence_section_count": single,
                      "banned_phrases_found": [p for p in BANNED_PHRASES if p in lower]})
        lengths += [len(_WORD.findall(s)) for s in sentences]
        sections_total += len(sections)
        single_total += single
    if not items:
        return {"status": "INSUFFICIENT_INPUT", "items": [], "single_sentence_section_ratio": None,
                "sentence_len_std_words": None, "passed": None, "parts_skipped": skipped,
                "execution_tool": "deterministic_code"}
    ratio = round(single_total / sections_total, 2) if sections_total else None
    mean = sum(lengths) / len(lengths)
    std = round(math.sqrt(sum((n - mean) ** 2 for n in lengths) / len(lengths)), 2)
    passed = ratio is not None and ratio <= MAX_SINGLE_SENTENCE_RATIO and std >= MIN_SENTENCE_LEN_STD
    return {"status": "OK", "items": items, "single_sentence_section_ratio": ratio,
            "sentence_len_std_words": std, "passed": passed, "parts_skipped": skipped,
            "execution_tool": "deterministic_code"}
