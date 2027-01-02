"""Deterministic HTML5, W3C ToC nesting, slot-leak, CTA, visual, JSON-LD & SSR parity auditor."""
from __future__ import annotations

import html as html_lib
import json
import re
import urllib.parse
from collections import Counter
from html.parser import HTMLParser
from typing import Any

from .schema_2026 import count_null_values

_STAGING_SUFFIXES = (".run.app", ".a.run.app", ".web.app", ".firebaseapp.com", ".cloudfunctions.net")
_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
_TOK_RE = re.compile(r"[a-z0-9]+")
_LEAKED_FIELD_ID_RE = re.compile(r"\bL[1-7]-(?:\d{3}|90X)\b")


def _is_staging_url(url: str) -> bool:
    try:
        host = (urllib.parse.urlsplit(str(url or "")).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return bool(host and any(host.endswith(s) for s in _STAGING_SUFFIXES))


class _AuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.in_hidden = False
        self.in_ld = False
        self.title_buf: list[str] = []
        self.text_buf: list[str] = []
        self.ld_buf: list[str] = []
        self.ld_blocks: list[str] = []
        self.tag_stack: list[str] = []
        self.id_stack: list[tuple[str, set[str]]] = []
        self.seen_ids: set[str] = set()
        self.duplicate_ids: list[str] = []
        self.fragment_targets: list[str] = []
        self.has_meta_desc = False
        self.meta_description = ""
        self.canonical_url = ""
        self.og_props: set[str] = set()
        self.has_twitter = False
        self.h1_count = 0
        self.invalid_nested_lists = 0
        self.empty_visual_slots = 0
        self.self_linking_ctas = 0
        self.images_missing_alt = 0
        self.faq_details_count = 0
        self.faq_grounding_links = 0
        self.in_faq_details = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "").strip() for k, v in attrs}
        classes = set(ad.get("class", "").split())
        eid = ad.get("id", "")
        if eid:
            if eid in self.seen_ids:
                if eid not in self.duplicate_ids:
                    self.duplicate_ids.append(eid)
            else:
                self.seen_ids.add(eid)
        if t in ("ul", "ol") and self.tag_stack and self.tag_stack[-1] in ("ul", "ol"):
            self.invalid_nested_lists += 1
        if t == "div" and "visual-slot" in classes and ad.get("aria-hidden", "").lower() == "true":
            self.empty_visual_slots += 1
        if t not in _VOID_TAGS:
            self.tag_stack.append(t)
            self.id_stack.append((t, {eid} if eid else set()))
        if eid and t in ("h1", "h2", "h3"):
            for at, aids in reversed(self.id_stack[:-1]):
                if at in ("section", "article", "header", "aside"):
                    aids.add(eid)
                    break
        if t == "title":
            self.in_title = True
        elif t in ("script", "style"):
            self.in_hidden = True
            if t == "script" and ad.get("type", "").lower() == "application/ld+json":
                self.in_ld = True
                self.ld_buf = []
        elif t == "meta":
            if ad.get("name", "").lower() == "description" and ad.get("content"):
                self.has_meta_desc = True
                self.meta_description = ad.get("content", "")
            if ad.get("property", "").lower().startswith("og:") and ad.get("content"):
                self.og_props.add(ad["property"].lower())
            if ad.get("name", "").lower() == "twitter:card" and ad.get("content"):
                self.has_twitter = True
        elif t == "link" and ad.get("rel", "").lower() == "canonical":
            self.canonical_url = ad.get("href", "")
        elif t == "h1":
            self.h1_count += 1
        elif t == "details":
            self.faq_details_count += 1
            self.in_faq_details = True
        elif t == "a":
            href = ad.get("href", "")
            if href.startswith("#") and len(href) > 1:
                frag = href[1:]
                if frag not in self.fragment_targets:
                    self.fragment_targets.append(frag)
                if self.in_faq_details:
                    self.faq_grounding_links += 1
                if "cta-button" in classes and any(frag in aids for _, aids in self.id_stack):
                    self.self_linking_ctas += 1
        elif t == "img" and not ad.get("alt"):
            self.images_missing_alt += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t == "details":
            self.in_faq_details = False
        elif t in ("script", "style"):
            if t == "script" and self.in_ld:
                self.ld_blocks.append("".join(self.ld_buf))
                self.in_ld = False
            self.in_hidden = False
        if t not in _VOID_TAGS:
            for idx in range(len(self.tag_stack) - 1, -1, -1):
                if self.tag_stack[idx] == t:
                    del self.tag_stack[idx:]
                    del self.id_stack[idx:]
                    break

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_buf.append(data)
        if self.in_ld:
            self.ld_buf.append(data)
        if not self.in_hidden:
            self.text_buf.append(data)


def compute_ssr_parity(markdown_text: str, html_text: str) -> float:
    md_clean = re.sub(r"<!--.*?-->", "", str(markdown_text or ""), flags=re.DOTALL)
    md_clean = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", md_clean)
    md_toks = Counter(_TOK_RE.findall(md_clean.lower()))
    total = sum(md_toks.values())
    if not total:
        return 1.0
    html_clean = re.sub(r"<!--.*?-->", "", str(html_text or ""), flags=re.DOTALL)
    html_clean = re.sub(r"<(script|style|head)\b.*?</\1>", "", html_clean, flags=re.DOTALL | re.I)
    html_toks = Counter(_TOK_RE.findall(html_lib.unescape(re.sub(r"<[^>]+>", " ", html_clean)).lower()))
    return round(sum(min(c, html_toks.get(k, 0)) for k, c in md_toks.items()) / total, 4)


def audit_html_deliverable(html_text: str, markdown_text: str = "") -> dict[str, Any]:
    """Run all deterministic HTML5, W3C ToC, slot-leak, CTA, visual, JSON-LD & SSR checks."""
    p = _AuditParser()
    p.feed(str(html_text or ""))
    p.close()
    visible = " ".join(p.text_buf)
    leaked_slots = sorted(set(re.findall(r"\bSlot:\s*[a-z]+_[a-z]+\b", visible)))
    leaked_field_ids = sorted(set(_LEAKED_FIELD_ID_RE.findall(visible)))
    duplicate_ids = sorted(p.duplicate_ids)
    broken_fragment_links = sorted(f for f in p.fragment_targets if f not in p.seen_ids)
    lowercase_uk = len(re.findall(r"\buk\b", visible))
    null_ld = 0
    for blk in p.ld_blocks:
        try:
            null_ld += count_null_values(json.loads(blk.strip().replace("<\\/", "</")))
        except Exception:
            pass
    parity = compute_ssr_parity(markdown_text, html_text) if markdown_text else 1.0

    issues: list[str] = []
    warnings: list[str] = []
    score = 100
    title_txt = "".join(p.title_buf).strip()
    if not title_txt:
        issues.append("Missing <title>")
        score -= 15
    elif len(title_txt) > 60:
        warnings.append(f"Title length {len(title_txt)} > 60 chars; may truncate in SERPs.")
    if not p.has_meta_desc:
        issues.append("Missing meta description")
        score -= 10
    else:
        desc_len = len(p.meta_description.strip())
        if desc_len < 120 or desc_len > 160:
            warnings.append(f"Meta description length {desc_len} outside recommended 120-160 chars.")
    if not {"og:title", "og:description"}.issubset(p.og_props):
        issues.append("Missing OpenGraph tags")
        score -= 10
    if not p.has_twitter:
        issues.append("Missing Twitter card tag")
        score -= 5
    if not p.ld_blocks:
        issues.append("Missing JSON-LD script")
        score -= 10
    if p.h1_count != 1:
        issues.append(f"Expected 1 <h1>, found {p.h1_count}")
        score -= 15
    if p.invalid_nested_lists:
        issues.append(f"{p.invalid_nested_lists} invalid nested <ul>/<ol> directly inside <ul>/<ol>")
        score -= 15
    if p.empty_visual_slots:
        issues.append(f"{p.empty_visual_slots} empty aria-hidden visual-slot placeholder(s)")
        score -= 15
    if leaked_slots:
        issues.append(f"Leaked internal slot label(s): {leaked_slots}")
        score -= 20
    if leaked_field_ids:
        issues.append(f"Leaked internal column ID(s) in prose: {leaked_field_ids}")
        score -= 20
    if duplicate_ids:
        issues.append(f"Duplicate DOM id(s): {duplicate_ids}")
        score -= 10
    if broken_fragment_links:
        issues.append(f"Broken internal fragment link(s): {broken_fragment_links}")
        score -= 10
    if p.self_linking_ctas:
        issues.append(f"{p.self_linking_ctas} self-linking CTA button(s)")
        score -= 15
    if null_ld:
        issues.append(f"{null_ld} null JSON-LD property value(s)")
        score -= 20
    if lowercase_uk:
        issues.append(f"{lowercase_uk} lowercase 'uk' token(s) in visible prose")
        score -= 5
    if p.images_missing_alt:
        issues.append(f"{p.images_missing_alt} image(s) missing alt text")
        score -= 5
    if markdown_text and parity < 0.98:
        issues.append(f"SSR token parity {parity} below 0.98")
        score -= 10
    if _is_staging_url(p.canonical_url):
        warnings.append("Canonical URL uses a staging/hosting domain (*.run.app); replace with your production domain before publishing.")

    score = max(0, score)
    return {
        "passed": not issues,
        "score_0_100": score,
        "canonical_url": p.canonical_url,
        "h1_count": p.h1_count,
        "invalid_nested_lists": p.invalid_nested_lists,
        "empty_visual_slots": p.empty_visual_slots,
        "leaked_slot_labels": leaked_slots,
        "leaked_field_ids": leaked_field_ids,
        "seen_ids": sorted(p.seen_ids),
        "duplicate_ids": duplicate_ids,
        "broken_fragment_links": broken_fragment_links,
        "self_linking_ctas": p.self_linking_ctas,
        "json_ld_null_values": null_ld,
        "lowercase_uk_hits": lowercase_uk,
        "faq_details_count": p.faq_details_count,
        "faq_grounding_links_count": p.faq_grounding_links,
        "ssr_token_parity": parity,
        "issues": issues,
        "warnings": warnings,
    }
