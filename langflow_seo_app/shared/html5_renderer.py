"""Clean HTML5 SSR & Markdown renderer fixing slot leaks, CTAs, ToC nesting, visual slots & FAQ links."""
from __future__ import annotations

import html as html_lib
import json
import re
from html.parser import HTMLParser
from typing import Any

from .faq_grounder import SlugRegistry, reground_deep_faqs
from .schema_2026 import build_clean_json_ld
from .text_hygiene import normalize_acronym_casing

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_PART_META = (
    ("L4-901", 1, "Overview"),
    ("L4-902", 2, "Core Scope"),
    ("L4-903", 3, "Process & Engagement"),
    ("L4-904", 4, "Methodology & Pricing Criteria"),
    ("L4-905", 5, "Pitfalls & Boundaries"),
    ("L4-906", 6, "Next Steps"),
)
_CSS = (
    "body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;line-height:1.65;color:#14213d;"
    "max-width:52rem;margin:0 auto;padding:1.25rem}"
    "header.hero{padding:1.5rem 0;border-bottom:1px solid #d9dee8}"
    ".cta-card{border:1px solid #1d4ed8;border-radius:.5rem;padding:1rem;margin:1rem 0;background:#f5f8ff}"
    ".cta-button{display:inline-block;background:#1d4ed8;color:#fff;padding:.7rem 1.2rem;border-radius:.4rem;"
    "font-weight:700;text-decoration:none;border:0;cursor:pointer}"
    ".microcopy{font-size:.9rem;margin:.5rem 0 0}.callout{border-left:4px solid #1d4ed8;padding:.5rem 1rem;"
    "margin:1.25rem 0;background:#f8fafc}table{border-collapse:collapse;width:100%;margin:1rem 0}"
    "th,td{border:1px solid #d9dee8;padding:.45rem .65rem;text-align:left}"
    "details{border:1px solid #d9dee8;border-radius:.4rem;padding:.65rem 1rem;margin:.6rem 0}"
    "summary{cursor:pointer;font-weight:600}.enquiry-section{border:1px solid #1d4ed8;border-radius:.5rem;"
    "padding:1.25rem;margin:1.5rem 0;background:#f5f8ff}.enquiry-form label{display:block;font-weight:600;"
    "margin:.6rem 0 .2rem}.enquiry-form input,.enquiry-form textarea{width:100%;padding:.5rem;"
    "border:1px solid #cbd5e1;border-radius:.3rem;font:inherit;box-sizing:border-box}"
)


def _esc(val: Any) -> str:
    return html_lib.escape(str(val), quote=True)


def _humanize(slug: str) -> str:
    words = re.sub(r"[_\-]+", " ", str(slug or "")).strip().split()
    return " ".join(w.upper() if w.lower() in ("cta", "sla", "faq", "roi", "usp", "uk", "jct", "nec") else w.capitalize() for w in words)


def _safe_href(url: str) -> str:
    u = str(url or "").strip()
    if re.match(r"^(https?://|mailto:|tel:|/|#)", u, re.I):
        return u
    return "#"


def _inline(text: str) -> str:
    s = html_lib.escape(str(text), quote=False)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{_esc(_safe_href(html_lib.unescape(m.group(2))))}">{m.group(1)}</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return s


def _md_to_html(md: str, heading_ids: list[str] | None = None) -> str:
    ids = iter(heading_ids) if heading_ids is not None else None
    lines = str(md or "").replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        ln = lines[i]
        if not ln.strip():
            i += 1
            continue
        if ln.lstrip().startswith("```"):
            lang = re.sub(r"[^A-Za-z0-9_+-]+", "", ln.lstrip()[3:].strip())
            i += 1
            code_lines: list[str] = []
            while i < n and not lines[i].lstrip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            cls = f' class="language-{_esc(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html_lib.escape(chr(10).join(code_lines), quote=False)}</code></pre>")
            continue
        hm = _HEADING_RE.match(ln.strip())
        if hm:
            lvl = len(hm.group(1))
            hid = next(ids, None) if ids is not None else None
            out.append(f"<h{lvl}{' id=\"' + _esc(hid) + '\"' if hid else ''}>{_inline(hm.group(2))}</h{lvl}>")
            i += 1
            continue
        if ln.lstrip().startswith("|") and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]):
            hdr = [c.strip() for c in ln.strip().strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th = "".join(f'<th scope="col">{_inline(c)}</th>' for c in hdr)
            tb = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(f"<table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table>")
            continue
        if _LIST_RE.match(ln):
            tag = "ol" if _LIST_RE.match(ln).group(2)[0].isdigit() else "ul"  # type: ignore[union-attr]
            items: list[str] = []
            while i < n and _LIST_RE.match(lines[i]):
                items.append(f"<li>{_inline(_LIST_RE.match(lines[i]).group(3))}</li>")  # type: ignore[union-attr]
                i += 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue
        if ln.lstrip().startswith(">"):
            buf: list[str] = []
            while i < n and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append(f"<blockquote>{_md_to_html(chr(10).join(buf))}</blockquote>")
            continue
        buf = [ln.strip()]
        i += 1
        while i < n and lines[i].strip() and not (_HEADING_RE.match(lines[i].strip()) or _LIST_RE.match(lines[i]) or lines[i].lstrip().startswith(("|", ">", "```"))):
            buf.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_inline(' '.join(buf))}</p>")
    return "\n".join(out)


def _norm_offer_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def _format_offer_stack(offer_raw: Any) -> tuple[str, str]:
    """Render L3-905 Conversion Offer Stack with zero leaked internal slot labels, primary_cta dupes, or duplicate copy."""
    if not isinstance(offer_raw, dict):
        return "", ""
    lines = ["## Conversion Offer Stack", ""]
    seen_texts: set[str] = set()
    summary = normalize_acronym_casing(str(offer_raw.get("summary") or "").strip())
    if summary:
        seen_texts.add(_norm_offer_text(summary))
        lines += [summary, ""]
    for label, key in (("Core offer", "core_offer"), ("Pricing framing", "pricing_framing"), ("Timeline", "timeline_promise")):
        val = str(offer_raw.get(key) or "").strip()
        if val:
            norm_val = normalize_acronym_casing(val)
            norm_key = _norm_offer_text(norm_val)
            if norm_key not in seen_texts:
                seen_texts.add(norm_key)
                lines.append(f"- **{label}:** {norm_val}")
    for anchor_key in ("value_anchors", "included_components", "deliverables"):
        for it in (offer_raw.get(anchor_key) or []):
            if isinstance(it, str) and it.strip():
                txt = normalize_acronym_casing(it.strip())
                txt_key = _norm_offer_text(txt)
                if txt_key not in seen_texts:
                    seen_texts.add(txt_key)
                    lines.append(f"- {txt}")
            elif isinstance(it, dict):
                nm = normalize_acronym_casing(str(it.get("component") or it.get("title") or it.get("name") or "").strip())
                bn = normalize_acronym_casing(str(it.get("benefit") or it.get("description") or it.get("copy") or "").strip())
                body_key = _norm_offer_text(bn or nm)
                full_key = _norm_offer_text(f"{nm}: {bn}") if (nm and bn) else body_key
                if body_key and body_key not in seen_texts and full_key not in seen_texts:
                    seen_texts.add(body_key)
                    seen_texts.add(full_key)
                    if nm and bn:
                        lines.append(f"- **{nm}:** {bn}")
                    elif nm or bn:
                        lines.append(f"- {nm or bn}")
    for it in (offer_raw.get("items") or []):
        if not isinstance(it, dict):
            continue
        slot_raw = str(it.get("slot") or "").strip().lower()
        if slot_raw == "primary_cta":
            continue
        label = normalize_acronym_casing(
            str(it.get("title") or it.get("label") or it.get("name") or "").strip()
            or (_humanize(slot_raw) if slot_raw else "Included Detail")
        )
        copy_txt = normalize_acronym_casing(str(it.get("copy") or it.get("text") or it.get("description") or "").strip())
        if copy_txt:
            body_key = _norm_offer_text(copy_txt)
            full_key = _norm_offer_text(f"{label}: {copy_txt}")
            if body_key not in seen_texts and full_key not in seen_texts:
                seen_texts.add(body_key)
                seen_texts.add(full_key)
                lines.append(f"- **{label}:** {copy_txt}")
    guarantee = normalize_acronym_casing(str(offer_raw.get("risk_reversal_guarantee") or offer_raw.get("guarantee") or "").strip())
    if guarantee:
        lines += ["", f"> **Risk-Reversal Guarantee:** {guarantee}"]
    return ("\n".join(lines).strip() + "\n", guarantee) if len(lines) > 2 else ("", "")


def _render_visual_slot(field_id: str, role: str, slot_id: str, item: dict[str, Any]) -> tuple[str, str]:
    w = item.get("width") if isinstance(item.get("width"), int) and item.get("width") > 0 else None
    h = item.get("height") if isinstance(item.get("height"), int) and item.get("height") > 0 else None
    dims = f" | {w}x{h}" if (w and h) else ""
    comment = f"<!-- visual-placement: {field_id} | {role} | slot={slot_id}{dims} -->"
    url = str(item.get("asset_url") or item.get("image_url") or item.get("url") or "").strip()
    if re.match(r"^(https?://|/)", url):
        alt = normalize_acronym_casing(str(item.get("alt_text") or _humanize(slot_id)))
        wh_attrs = f' width="{w}" height="{h}"' if (w and h) else ""
        return (
            comment,
            f'{comment}\n<figure data-field="{_esc(field_id)}" data-slot="{_esc(slot_id)}">'
            f'<img src="{_esc(url)}" alt="{_esc(alt)}"{wh_attrs} loading="lazy">'
            f'<figcaption>{_esc(alt)}</figcaption></figure>',
        )
    return comment, comment  # ZERO empty aria-hidden visual-slot divs


_FRAG_STOPWORDS = frozenset({
    "a", "an", "the", "of", "for", "to", "in", "on", "at", "by", "with", "from",
    "and", "or", "is", "are", "be", "how", "what", "when", "where", "why",
    "your", "our", "this", "that", "these", "those",
})
_CTA_FALLBACK_TOKENS = frozenset({
    "enquiry", "inquiry", "review", "contact", "quote", "proposal",
    "booking", "book", "cta", "start",
})
_CTA_FALLBACK_PHRASES = ("get-in-touch",)
_FORM_CONTROL_TAGS = frozenset({"input", "textarea", "select", "option", "button", "label"})
_HTML_SKIP_BLOCKS_RE = re.compile(r"(<script\b.*?</script>|<style\b.*?</style>|<!--.*?-->)", re.DOTALL | re.IGNORECASE)
_A_FRAG_HREF_RE = re.compile(r'(<a\b[^>]*?\s+href\s*=\s*)(["\'])#([^"\'\s>]+)\2', re.IGNORECASE)


class _DomIdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.dom_ids: set[str] = set()
        self.target_ids: list[str] = []
        self._in_hidden = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._in_hidden = True
            return
        if self._in_hidden:
            return
        for k, v in attrs:
            if k.lower() == "id" and v:
                eid = v.strip()
                if eid:
                    if eid not in self.dom_ids:
                        self.dom_ids.add(eid)
                        if t not in _FORM_CONTROL_TAGS:
                            self.target_ids.append(eid)
                    break

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("script", "style"):
            self._in_hidden = False


def _match_dom_fragment(slug: str, target_ids: list[str], dom_ids: set[str]) -> str | None:
    raw_slug = str(slug or "").strip()
    if not raw_slug or raw_slug in dom_ids:
        return raw_slug or None
    slug_low = raw_slug.lower()
    if slug_low in dom_ids:
        return slug_low
    raw_toks = re.findall(r"[a-z0-9]+", slug_low)
    if not raw_toks:
        return None
    core_toks = [t for t in raw_toks if t not in _FRAG_STOPWORDS] or raw_toks
    raw_set = set(raw_toks)
    core_set = set(core_toks)
    core_joined = "-".join(core_toks)

    best_cid: str | None = None
    best_rank: tuple[int, int, float, int, int] = (-1, -1, 0.0, 0, 0)
    for idx, cid in enumerate(target_ids):
        cid_low = cid.lower()
        c_raw_toks = re.findall(r"[a-z0-9]+", cid_low)
        if not c_raw_toks:
            continue
        c_core_toks = [t for t in c_raw_toks if t not in _FRAG_STOPWORDS] or c_raw_toks
        c_raw_set = set(c_raw_toks)
        c_core_set = set(c_core_toks)
        c_core_joined = "-".join(c_core_toks)

        exact_core = core_joined == c_core_joined
        exact_substr = len(raw_toks) >= 2 and (
            bool(re.search(rf"(?:^|-){re.escape(slug_low)}(?:-|$)", cid_low))
            or (len(core_toks) >= 2 and bool(re.search(rf"(?:^|-){re.escape(core_joined)}(?:-|$)", c_core_joined)))
        )
        jaccard_core = len(core_set & c_core_set) / len(core_set | c_core_set)
        jaccard_raw = len(raw_set & c_raw_set) / len(raw_set | c_raw_set)
        jaccard = max(jaccard_core, jaccard_raw)

        if not (exact_core or exact_substr or jaccard >= 0.6):
            continue
        rank = (
            1 if exact_core else 0,
            1 if exact_substr else 0,
            round(jaccard, 6),
            -abs(len(c_raw_toks) - len(raw_toks)),
            -idx,
        )
        if rank > best_rank:
            best_rank = rank
            best_cid = cid

    if best_cid is not None:
        return best_cid
    if "request-review" in dom_ids and (
        (raw_set & _CTA_FALLBACK_TOKENS) or any(p in slug_low for p in _CTA_FALLBACK_PHRASES)
    ):
        return "request-review"
    return None


def repair_internal_fragment_links(html_text: str, markdown_text: str = "") -> tuple[str, str]:
    """Deterministically repair broken internal #fragment links against actual DOM IDs."""
    html_s = str(html_text or "")
    md_s = str(markdown_text or "")
    if not html_s:
        return html_s, md_s

    collector = _DomIdCollector()
    collector.feed(html_s)
    collector.close()
    if not collector.dom_ids:
        return html_s, md_s

    repairs: dict[str, str] = {}

    def _repl(m: re.Match[str]) -> str:
        prefix, quote, raw_frag = m.group(1), m.group(2), m.group(3)
        frag = html_lib.unescape(raw_frag).strip()
        if not frag or frag in collector.dom_ids:
            return m.group(0)
        target = _match_dom_fragment(frag, collector.target_ids, collector.dom_ids)
        if not target or target == frag:
            return m.group(0)
        repairs[frag] = target
        return f"{prefix}{quote}#{_esc(target)}{quote}"

    chunks = _HTML_SKIP_BLOCKS_RE.split(html_s)
    for idx in range(0, len(chunks), 2):
        chunks[idx] = _A_FRAG_HREF_RE.sub(_repl, chunks[idx])
    repaired_html = "".join(chunks)

    repaired_md = md_s
    if md_s and repairs:
        md_chunks = re.split(r"(```[\s\S]*?```|`[^`]*`)", md_s)
        for idx in range(0, len(md_chunks), 2):
            md_chunks[idx] = re.sub(
                r"\]\(#([^)\s]+)",
                lambda mm: f"](#{repairs.get(mm.group(1), mm.group(1))}",
                md_chunks[idx],
            )
        repaired_md = "".join(md_chunks)

    return repaired_html, repaired_md


def render_deliverable(
    fields: dict[str, Any],
    *,
    site_base_url: str = "",
    analysis_date: str = "",
    cta_url: str = "",
    enquiry_email: str = "",
    form_action_url: str = "",
    asset_manifest: dict[str, Any] | None = None,
    include_faq_schema: bool = True,
    brand_name: str = "",
) -> dict[str, Any]:
    """Compile clean Markdown, W3C-valid HTML5 SSR, re-grounded FAQs, and zero-null JSON-LD."""
    reg = SlugRegistry()
    hero = fields.get("L3-904") if isinstance(fields.get("L3-904"), dict) else {}
    seo_title = normalize_acronym_casing(str(fields.get("L4-301") or hero.get("headline") or "Service Guide").strip())
    h1 = normalize_acronym_casing(str(hero.get("headline") or seo_title).strip())
    meta_desc = normalize_acronym_casing(str(fields.get("L4-302") or hero.get("subheadline") or "").strip())
    subhead = normalize_acronym_casing(str(hero.get("subheadline") or meta_desc).strip())
    slug = re.sub(r"[^a-z0-9]+", "-", str(fields.get("L4-303") or seo_title).lower()).strip("-") or "page"
    base = str(site_base_url or fields.get("L1-007") or "").strip().rstrip("/")
    canonical = f"{base}/{slug}" if re.match(r"^https?://", base, re.I) else ""
    reg.make(h1)
    reg.make("Table of Contents")

    parts: list[dict[str, Any]] = []
    for fid, n, default_role in _PART_META:
        raw = str(fields.get(fid) or "").strip()
        if not raw:
            continue
        lines = raw.replace("\r\n", "\n").split("\n")
        title = default_role
        if lines and _HEADING_RE.match(lines[0].strip()):
            title = re.sub(r"^part\s*0?\d+\s*[:\u2013\u2014\-]\s*", "", _HEADING_RE.match(lines[0].strip()).group(2), flags=re.I).strip()  # type: ignore[union-attr]
            lines = lines[1:]
        norm_title = normalize_acronym_casing(f"Part {n:02d}: {title}")
        body = normalize_acronym_casing("\n".join(lines).strip())
        full_md = f"## {norm_title}\n\n{body}\n"
        raw_heads: list[tuple[int, str]] = []
        in_fence = False
        for ln in full_md.splitlines():
            if ln.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if not in_fence and not ln.lstrip().startswith(">") and (m := _HEADING_RE.match(ln.strip())):
                raw_heads.append((len(m.group(1)), m.group(2).strip()))
        hids = [reg.make(t) for _, t in raw_heads]
        parts.append({"n": n, "field_id": fid, "title": norm_title, "body_md": full_md, "headings": [(l, t, hid) for (l, t), hid in zip(raw_heads, hids)], "hids": hids, "visuals": []})

    # Attach unique visual slots (never duplicated, never empty aria-hidden divs)
    manifest = asset_manifest if isinstance(asset_manifest, dict) else {}

    def _merge_asset(slot_id: str, item: dict[str, Any]) -> dict[str, Any]:
        ov = manifest.get(slot_id)
        if isinstance(ov, dict):
            return {**item, **ov}
        return item

    by_n = {p["n"]: p for p in parts}
    hero_vis_md = hero_vis_html = hero_image_url = ""
    if isinstance(fields.get("L5-902"), dict) or "L5-902-hero" in manifest:
        items = list((fields.get("L5-902") or {}).get("items") or []) if isinstance(fields.get("L5-902"), dict) else []
        it0 = items[0] if items and isinstance(items[0], dict) else {}
        merged_hero = _merge_asset("L5-902-hero", it0)
        hero_image_url = str(merged_hero.get("asset_url") or merged_hero.get("image_url") or merged_hero.get("url") or "").strip()
        hero_vis_md, hero_vis_html = _render_visual_slot("L5-902", "hero", "L5-902-hero", merged_hero)
    for fid, role, targets in (("L5-903", "editorial_illustration", (2, 3, 5)), ("L5-904", "infographic", (4, 2))):
        src_items = fields.get(fid).get("items") if isinstance(fields.get(fid), dict) else []
        clean_src = [it for it in (src_items or []) if isinstance(it, dict)]
        for idx, tgt_n in enumerate(targets):
            slot_id = f"{fid}-{idx + 1}"
            if idx < len(clean_src) or slot_id in manifest:
                base_it = clean_src[idx] if idx < len(clean_src) else {}
                tgt = by_n.get(tgt_n)
                if tgt:
                    tgt["visuals"].append(_render_visual_slot(fid, role, slot_id, _merge_asset(slot_id, base_it)))

    offer_md, _guarantee = _format_offer_stack(fields.get("L3-905"))
    offer_id = reg.make("Conversion Offer Stack") if offer_md else ""
    cta_label = normalize_acronym_casing(str(hero.get("primary_cta") if isinstance(hero.get("primary_cta"), str) else ((hero.get("primary_cta") or {}).get("copy") or (hero.get("primary_cta") or {}).get("label") or "")).strip())
    explicit_cta = str(cta_url or hero.get("cta_url") or "").strip()
    if explicit_cta and re.match(r"^(https?://|mailto:|tel:|/)", explicit_cta, re.I):
        cta_href, has_form, enquiry_id, enquiry_title = explicit_cta, False, "", ""
    elif enquiry_email and "@" in enquiry_email:
        cta_href, has_form, enquiry_id, enquiry_title = f"mailto:{enquiry_email.strip()}", False, "", ""
    else:
        enquiry_id = reg.make("Request Review")
        enquiry_title = f"Next Step: {cta_label or 'Submit Your Enquiry'}"
        cta_href, has_form = f"#{enquiry_id}", True

    raw_faqs = (fields.get("L4-907") or {}).get("items", []) if isinstance(fields.get("L4-907"), dict) else []
    faqs = reground_deep_faqs(raw_faqs, parts)
    faq_id = reg.make("Frequently Asked Questions") if faqs else ""
    for f_it in faqs:
        f_it["id"] = reg.make(f_it["question"])

    json_ld = build_clean_json_ld(
        fields.get("L4-910"),
        title=seo_title,
        description=meta_desc,
        canonical=canonical,
        analysis_date=analysis_date,
        faq_items=faqs,
        include_faq_schema=include_faq_schema,
        brand_name=brand_name,
        hero_image_url=hero_image_url,
    )

    # Build ToC including ALL H2 and H3 subsections + Offer + Enquiry + FAQ
    toc_entries: list[tuple[int, str, str]] = []
    for p in parts:
        for k, (lvl, txt, hid) in enumerate(p["headings"]):
            toc_entries.append((1 if k == 0 else 2, txt, hid))
        if p["n"] == 3 and offer_id:
            toc_entries.append((1, "Conversion Offer Stack", offer_id))
    if has_form:
        toc_entries.append((1, enquiry_title, enquiry_id))
    if faq_id:
        toc_entries.append((1, "Frequently Asked Questions", faq_id))

    # Markdown render
    md_lines = [f"# {h1}", ""]
    if hero_vis_md:
        md_lines += [hero_vis_md, ""]
    if subhead:
        md_lines += [f"**{subhead}**", ""]
    if cta_label:
        md_lines += [f"[**{cta_label}**]({cta_href})", ""]
    md_lines += ["## Table of Contents", ""] + [f"{'  ' * (d - 1)}- [{t}](#{hid})" for d, t, hid in toc_entries] + [""]
    for p in parts:
        md_lines += [p["body_md"].rstrip(), ""] + [vmd for vmd, _ in p["visuals"]]
        if p["n"] == 3 and offer_md:
            md_lines += [offer_md.rstrip(), ""]
    if has_form:
        md_lines += [f"## {enquiry_title}", "", "Share your name, work email, and a brief summary of your enquiry to receive a confidential written response before any paid work begins.", ""]
    if faqs:
        md_lines += ["## Frequently Asked Questions", ""]
        for fq in faqs:
            g_txt = f"{fq['grounded_label']} \u2014 {fq['grounded_heading']}" if fq.get("grounded_heading") else fq["grounded_label"]
            md_lines += [f"### {fq['question']}", "", fq["answer"], "", f"*Grounded in [{g_txt}]({fq['grounded_href']}).*", ""]
    md_out = re.sub(r"\n{3,}", "\n\n", "\n".join(md_lines)).strip() + "\n"

    # Valid W3C nested HTML5 ToC (sub-<ul> strictly inside parent <li>)
    toc_html = ['<nav aria-label="Table of Contents">', "<h2>Table of Contents</h2>", "<ul>"]
    li_open = sub_open = False
    for depth, txt, hid in toc_entries:
        link = f'<a href="#{_esc(hid)}">{_esc(txt)}</a>'
        if depth == 2 and li_open:
            if not sub_open:
                toc_html.append("<ul>")
                sub_open = True
            toc_html.append(f"<li>{link}</li>")
        else:
            if sub_open:
                toc_html.append("</ul>")
                sub_open = False
            if li_open:
                toc_html.append("</li>")
            toc_html.append(f"<li>{link}")
            li_open = True
    if sub_open:
        toc_html.append("</ul>")
    if li_open:
        toc_html.append("</li>")
    toc_html += ["</ul>", "</nav>"]

    ld_str = json.dumps(json_ld, ensure_ascii=False, indent=2).replace("</", "<\\/")
    head = [
        "<!DOCTYPE html>", '<html lang="en">', "<head>",
        '<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_esc(seo_title)}</title>",
        f'<meta name="description" content="{_esc(meta_desc)}">',
        '<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1">',
    ]
    if canonical:
        head += [f'<link rel="canonical" href="{_esc(canonical)}">', f'<meta property="og:url" content="{_esc(canonical)}">']
    head += [
        '<meta property="og:type" content="article">',
        f'<meta property="og:title" content="{_esc(seo_title)}">',
        f'<meta property="og:description" content="{_esc(meta_desc)}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{_esc(seo_title)}">',
        f'<meta name="twitter:description" content="{_esc(meta_desc)}">',
        f'<script type="application/ld+json">\n{ld_str}\n</script>',
        f"<style>{_CSS}</style>", "</head>", "<body>",
    ]
    body = ['<header class="hero">', f"<h1>{_inline(h1)}</h1>"]
    if hero_vis_html:
        body.append(hero_vis_html)
    if subhead:
        body.append(f"<p><strong>{_inline(subhead)}</strong></p>")
    if cta_label:
        body.append(f'<aside class="cta-card"><a class="cta-button" href="{_esc(_safe_href(cta_href))}">{_inline(cta_label)}</a></aside>')
    body.append("</header>")
    body += toc_html + ["<main>", "<article>"]
    for p in parts:
        body.append("<section>\n" + _md_to_html(p["body_md"], p["hids"]) + "\n" + "\n".join(vh for _, vh in p["visuals"]) + "\n</section>")
        if p["n"] == 3 and offer_md:
            body.append(f'<section class="offer-stack">\n{_md_to_html(offer_md, [offer_id])}\n</section>')
    if has_form:
        safe_action = str(form_action_url or "").strip()
        if safe_action and re.match(r"^(https?://|/)", safe_action, re.I):
            form_tag = f'<form class="enquiry-form" method="post" action="{_esc(safe_action)}">'
        else:
            form_tag = '<form class="enquiry-form" method="post" action="" data-endpoint-status="connect-cms-form-endpoint">'
        body.append(
            f'<section id="{_esc(enquiry_id)}" class="enquiry-section">'
            f'<h2>{_esc(enquiry_title)}</h2>'
            "<p>Share your name, work email, and a brief summary of your enquiry to receive a confidential written response before any paid work begins.</p>"
            f"{form_tag}"
            '<label for="enq-name">Name</label><input id="enq-name" name="name" type="text" required>'
            '<label for="enq-email">Work email</label><input id="enq-email" name="email" type="email" required>'
            '<label for="enq-summary">Project / brief summary</label><textarea id="enq-summary" name="summary" rows="4" required></textarea>'
            '<p><button class="cta-button" type="submit">Send enquiry</button></p>'
            "</form></section>"
        )
    if faqs:
        faq_html = ["<section>", f'<h2 id="{_esc(faq_id)}">Frequently Asked Questions</h2>']
        for fq in faqs:
            g_txt = f"{fq['grounded_label']} \u2014 {fq['grounded_heading']}" if fq.get("grounded_heading") else fq["grounded_label"]
            faq_html.append(
                f'<details id="{_esc(fq["id"])}"><summary>{_esc(fq["question"])}</summary>'
                f"{_md_to_html(fq['answer'])}"
                f'<p><em>Grounded in <a href="{_esc(fq["grounded_href"])}">{_esc(g_txt)}</a>.</em></p></details>'
            )
        faq_html.append("</section>")
        body.append("\n".join(faq_html))
    body += ["</article>", "</main>", "</body>", "</html>"]
    html_out = "\n".join(head + body) + "\n"
    html_out, md_out = repair_internal_fragment_links(html_out, md_out)
    return {"markdown": md_out, "html": html_out, "faqs": faqs, "json_ld": json_ld, "canonical_url": canonical}
