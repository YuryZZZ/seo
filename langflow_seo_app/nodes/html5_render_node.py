import html as html_lib
import json
import re
import urllib.parse
from collections import Counter
from html.parser import HTMLParser
from langflow.custom import Component
from langflow.io import DataInput, Output
from langflow.schema import Data

_KNOWN_ACRONYMS = {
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
    + "|".join(re.escape(k) for k in sorted(_KNOWN_ACRONYMS, key=len, reverse=True))
    + r")(?![A-Za-z0-9\-_])",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_PLACEHOLDER_URL_RE = re.compile(
    r"^https?://(?:www\.)?(?:example\.com|example\.org|example\.net)(?P<path>/[^#]*)?(?P<frag>#.*)?$",
    re.IGNORECASE,
)
_TRAILING_GROUNDED_RE = re.compile(
    r"(?:(?:^|(?<=[.!?\n]))\s*(?:\*|\(|\[)?\s*Grounded\s+in\s+(?:\[[^\]]+\]\([^)]*\)[^\n]*|(?:Part\s*0?[1-6]|L4-90[1-6])(?!\s+of\b)[^\n]*)"
    r"|\s+(?:\*|\(|\[)\s*Grounded\s+in\s+(?:\[[^\]]+\]\([^)]*\)[^\n]*|(?:Part\s*0?[1-6]|L4-90[1-6])[^\n]*))\s*$",
    re.IGNORECASE,
)
_STOPWORDS = frozenset({
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were", "will", "would",
    "could", "should", "have", "has", "had", "not", "but", "what", "when", "where", "which",
    "who", "how", "why", "can", "does", "did", "you", "your", "our", "they", "their", "them",
    "into", "over", "under", "about", "after", "before", "between", "during", "without", "within",
    "more", "most", "some", "any", "each", "only", "also", "than", "then", "there", "here", "such",
    "been", "being", "may", "might", "must", "shall", "its", "it", "is", "in", "on", "of", "to",
    "at", "by", "as", "an", "or", "if", "so", "no", "yes", "do", "we", "he", "she", "be", "up",
})
_PART_META = (
    ("L4-901", 1, "Overview"),
    ("L4-902", 2, "Core Scope"),
    ("L4-903", 3, "Process & Engagement"),
    ("L4-904", 4, "Methodology & Pricing Criteria"),
    ("L4-905", 5, "Pitfalls & Boundaries"),
    ("L4-906", 6, "Next Steps"),
)
_STAGING_SUFFIXES = (".run.app", ".a.run.app", ".web.app", ".firebaseapp.com", ".cloudfunctions.net")
_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
_TOK_RE = re.compile(r"[a-z0-9]+")
_LEAKED_FIELD_ID_RE = re.compile(r"\bL[1-7]-(?:\d{3}|90X)\b")
_TEMPLATE_TOKEN_RE = re.compile(r"\{\{[^{}\n]*\}\}")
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


def _norm_acronyms(text: str) -> str:
    s = str(text or "")
    if not s:
        return s
    chunks = _ACRONYM_SKIP_RE.split(s)
    for idx in range(0, len(chunks), 2):
        chunks[idx] = _ACRONYM_TOKEN_RE.sub(
            lambda m: _KNOWN_ACRONYMS[m.group(1).lower()] if m.group(1) == m.group(1).lower() else m.group(1),
            chunks[idx],
        )
    return "".join(chunks)


def _esc(val: object) -> str:
    return html_lib.escape(str(val), quote=True)


def _humanize(slug: str) -> str:
    words = re.sub(r"[_\-]+", " ", str(slug or "")).strip().split()
    return " ".join(w.upper() if w.lower() in ("cta", "sla", "faq", "roi", "usp", "uk", "jct", "nec") else w.capitalize() for w in words)


def _safe_href(url: str) -> str:
    u = str(url or "").strip()
    return u if re.match(r"^(https?://|mailto:|tel:|/|#)", u, re.I) else "#"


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
        if (hm := _HEADING_RE.match(ln.strip())):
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
        if (lm := _LIST_RE.match(ln)):
            tag = "ol" if lm.group(2)[0].isdigit() else "ul"
            items: list[str] = []
            while i < n and (lm_cur := _LIST_RE.match(lines[i])):
                items.append(f"<li>{_inline(lm_cur.group(3))}</li>")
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


def _format_offer_stack(offer_raw: object) -> tuple[str, str]:
    if not isinstance(offer_raw, dict):
        return "", ""
    lines = ["## Conversion Offer Stack", ""]
    seen_texts: set[str] = set()
    summary = _norm_acronyms(str(offer_raw.get("summary") or "").strip())
    if summary:
        seen_texts.add(_norm_offer_text(summary))
        lines += [summary, ""]
    for label, key in (("Core offer", "core_offer"), ("Pricing framing", "pricing_framing"), ("Timeline", "timeline_promise")):
        val = str(offer_raw.get(key) or "").strip()
        if val:
            norm_val = _norm_acronyms(val)
            norm_key = _norm_offer_text(norm_val)
            if norm_key not in seen_texts:
                seen_texts.add(norm_key)
                lines.append(f"- **{label}:** {norm_val}")
    for anchor_key in ("value_anchors", "included_components", "deliverables"):
        for it in (offer_raw.get(anchor_key) or []):
            if isinstance(it, str) and it.strip():
                txt = _norm_acronyms(it.strip())
                txt_key = _norm_offer_text(txt)
                if txt_key not in seen_texts:
                    seen_texts.add(txt_key)
                    lines.append(f"- {txt}")
            elif isinstance(it, dict):
                nm = _norm_acronyms(str(it.get("component") or it.get("title") or it.get("name") or "").strip())
                bn = _norm_acronyms(str(it.get("benefit") or it.get("description") or it.get("copy") or "").strip())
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
        label = _norm_acronyms(str(it.get("title") or it.get("label") or it.get("name") or "").strip() or (_humanize(slot_raw) if slot_raw else "Included Detail"))
        copy_txt = _norm_acronyms(str(it.get("copy") or it.get("text") or it.get("description") or "").strip())
        if copy_txt:
            body_key = _norm_offer_text(copy_txt)
            full_key = _norm_offer_text(f"{label}: {copy_txt}")
            if body_key not in seen_texts and full_key not in seen_texts:
                seen_texts.add(body_key)
                seen_texts.add(full_key)
                lines.append(f"- **{label}:** {copy_txt}")
    guarantee = _norm_acronyms(str(offer_raw.get("risk_reversal_guarantee") or offer_raw.get("guarantee") or "").strip())
    if guarantee:
        lines += ["", f"> **Risk Reversal Guarantee:** {guarantee}"]
    return ("\n".join(lines).strip() + "\n", guarantee) if len(lines) > 2 else ("", "")


def _render_visual_slot(field_id: str, role: str, slot_id: str, item: dict) -> tuple[str, str]:
    w = item.get("width") if isinstance(item.get("width"), int) and item.get("width") > 0 else None
    h = item.get("height") if isinstance(item.get("height"), int) and item.get("height") > 0 else None
    dims = f" | {w}x{h}" if (w and h) else ""
    comment = f"<!-- visual-placement: {field_id} | {role} | slot={slot_id}{dims} -->"
    url = str(item.get("asset_url") or item.get("image_url") or item.get("url") or "").strip()
    if re.match(r"^(https?://|/)", url):
        alt = _norm_acronyms(str(item.get("alt_text") or _humanize(slot_id)))
        wh = f' width="{w}" height="{h}"' if (w and h) else ""
        return (
            comment,
            f'{comment}\n<figure data-field="{_esc(field_id)}" data-slot="{_esc(slot_id)}">'
            f'<img src="{_esc(url)}" alt="{_esc(alt)}"{wh} loading="lazy"><figcaption>{_esc(alt)}</figcaption></figure>',
        )
    return comment, comment


def _strip_nulls(node: object) -> object:
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if v is None or v == "":
                continue
            cv = _strip_nulls(v)
            if cv not in (None, "", [], {}):
                out[k] = cv
        return out
    if isinstance(node, list):
        res = [_strip_nulls(el) for el in node if el is not None]
        return [el for el in res if el not in (None, "", [], {})]
    return node


def _count_nulls(node: object) -> int:
    if node is None:
        return 1
    if isinstance(node, dict):
        return sum(_count_nulls(v) for v in node.values())
    if isinstance(node, list):
        return sum(_count_nulls(el) for el in node)
    return 0


def _build_json_ld(raw_l4_910: object, *, title: str, description: str, canonical: str, analysis_date: str, faq_items: list[dict], include_faq: bool, brand_name: str, hero_image_url: str = "") -> dict:
    candidate: object = None
    if isinstance(raw_l4_910, dict):
        candidate = raw_l4_910.get("json_ld")
        if isinstance(candidate, str):
            try:
                candidate = json.loads(candidate)
            except ValueError:
                candidate = None
        if not (isinstance(candidate, dict) and isinstance(candidate.get("@graph"), list)):
            items = raw_l4_910.get("items")
            nodes = [it for it in (items or []) if isinstance(it, dict) and it.get("@type")]
            candidate = {"@context": "https://schema.org", "@graph": nodes} if nodes else None
    if not isinstance(candidate, dict) or not candidate.get("@graph"):
        gnodes: list[dict] = []
        if brand_name or canonical:
            org: dict = {
                "@type": "Organization",
                "@id": f"{canonical.split('://', 1)[0]}://{canonical.split('://', 1)[1].split('/', 1)[0]}/#organization" if "://" in canonical else "#organization",
                "name": brand_name or title,
            }
            if "://" in canonical:
                org["url"] = f"{canonical.split('://', 1)[0]}://{canonical.split('://', 1)[1].split('/', 1)[0]}"
            gnodes.append(org)
        wp: dict = {"@type": "WebPage", "name": _norm_acronyms(title), "description": _norm_acronyms(description), "inLanguage": "en-GB"}
        if canonical:
            wp["@id"], wp["url"] = f"{canonical}#webpage", canonical
        gnodes.append(wp)
        candidate = {"@context": "https://schema.org", "@graph": gnodes}

    if canonical and "://" in canonical:
        scheme_rest = canonical.split("://", 1)
        origin = f"{scheme_rest[0]}://{scheme_rest[1].split('/', 1)[0]}"

        def _rw(v: object) -> object:
            if isinstance(v, str):
                m = _PLACEHOLDER_URL_RE.match(v.strip())
                if not m:
                    return v
                p, f = m.group("path") or "", m.group("frag") or ""
                if p in ("", "/") and (not f or f.lower() in ("#organization", "#website", "#org", "#publisher")):
                    return origin.rstrip("/") + ("/" if f else "") + f
                return canonical + f
            if isinstance(v, list):
                return [_rw(x) for x in v]
            if isinstance(v, dict):
                return {k: _rw(val) for k, val in v.items()}
            return v

        candidate = _rw(candidate)

    cleaned = _strip_nulls(candidate)
    if not isinstance(cleaned, dict):
        cleaned = {"@context": "https://schema.org", "@graph": []}
    cleaned.setdefault("@context", "https://schema.org")
    raw_graph = cleaned.get("@graph") if isinstance(cleaned.get("@graph"), list) else []
    graph = [n for n in raw_graph if isinstance(n, dict) and "FAQPage" not in ([n.get("@type")] if isinstance(n.get("@type"), str) else list(n.get("@type") or []))]
    org_id = ""
    for node in graph:
        t = node.get("@type")
        types = [t] if isinstance(t, str) else list(t or [])
        if "Organization" in types and node.get("@id"):
            org_id = str(node["@id"])
            break
    iso_date = str(analysis_date or "").strip()
    has_iso = bool(re.match(r"^\d{4}-\d{2}-\d{2}", iso_date))
    hero_url = str(hero_image_url or "").strip()
    has_hero_img = bool(
        hero_url
        and not re.search(r"\s", hero_url)
        and re.match(r"^(?:https?://[^/\s]+|/)", hero_url, re.IGNORECASE)
    )
    img_id = f"{canonical}#primaryimage" if canonical else "#primaryimage"
    for node in graph:
        t = node.get("@type")
        types = [t] if isinstance(t, str) else list(t or [])
        if "WebPage" in types or "Article" in types:
            if org_id and "author" not in node:
                node["author"] = {"@id": org_id}
            if has_iso:
                node.setdefault("datePublished", iso_date)
                node.setdefault("dateModified", iso_date)
            if has_hero_img:
                node["primaryImageOfPage"] = {"@id": img_id}
                node["image"] = {"@id": img_id}
        if isinstance(node.get("keywords"), list):
            node["keywords"] = [_norm_acronyms(k) if isinstance(k, str) else k for k in node["keywords"]]
    if has_hero_img:
        existing_img = next((n for n in graph if n.get("@id") == img_id), None)
        if existing_img is not None:
            existing_img.setdefault("@type", "ImageObject")
            existing_img["url"] = hero_url
        else:
            graph.append({"@type": "ImageObject", "@id": img_id, "url": hero_url})
    if include_faq and faq_items:
        entities = [
            {"@type": "Question", "name": _norm_acronyms(str(it["question"]).strip()), "acceptedAnswer": {"@type": "Answer", "text": _norm_acronyms(str(it["answer"]).strip())}}
            for it in faq_items if isinstance(it, dict) and it.get("question") and it.get("answer")
        ]
        if entities:
            graph.append({"@type": "FAQPage", "@id": f"{canonical}#faq" if canonical else "#faq", "mainEntity": entities})
    cleaned["@graph"] = graph
    return cleaned


def _reground_faqs(raw_faqs: list, parts: list[dict]) -> list[dict]:
    def _toks(text: str) -> list[str]:
        clean = re.sub(r"[*_`#\[\]()]", " ", str(text or "")).lower()
        return [t for t in re.findall(r"[a-z0-9]+", clean) if t not in _STOPWORDS and (len(t) >= 3 or t.isdigit())]

    cleaned_raw: list[dict] = []
    for raw_it in (raw_faqs or []):
        if not isinstance(raw_it, dict):
            continue
        it = dict(raw_it)
        it["question"] = _norm_acronyms(str(it.get("question") or "").strip())
        it["answer"] = _TRAILING_GROUNDED_RE.sub("", _norm_acronyms(str(it.get("answer") or "").strip())).strip()
        cleaned_raw.append(it)
    if not cleaned_raw or not parts:
        return cleaned_raw

    slices: list[dict] = []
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
            start, end = h_idxs[k], (h_idxs[k + 1] if k + 1 < len(h_idxs) else len(lines))
            slices.append({"part_n": int(p["n"]), "field_id": str(p["field_id"]), "level": int(lvl), "is_wrapper": k == 0, "heading": str(htext), "anchor_id": str(hid), "text": "\n".join(lines[start:end])})

    by_part = {int(p["n"]): [sl for sl in slices if sl["part_n"] == int(p["n"])] for p in parts}
    part_toks = {int(p["n"]): _toks(str(p.get("body_md") or "")) for p in parts}
    part_head_toks = {int(p["n"]): set(_toks(" ".join(ht for _l, ht, _h in p.get("headings", [])))) for p in parts}
    all_toks = {t for ts in part_toks.values() for t in ts}
    doc_n = max(1, len(parts))
    idf = {t: 1.0 + max(0.0, (doc_n - sum(1 for ts in part_toks.values() if t in ts)) / doc_n) * 2.0 for t in all_toks}
    part_by_n = {int(p["n"]): p for p in parts}

    out: list[dict] = []
    for it in cleaned_raw:
        q_list, a_list = _toks(it["question"]), _toks(it["answer"])
        q_set, a_set = set(q_list), set(a_list)
        q_bg = {(q_list[i], q_list[i + 1]) for i in range(len(q_list) - 1)}
        m_claim = re.search(r"(?:L4-90|part\s*0?)([1-6])", str(it.get("grounded_in") or ""), re.I)
        claimed_n = int(m_claim.group(1)) if m_claim else 0

        scores: dict[int, float] = {}
        for pn, ts in part_toks.items():
            t_set = set(ts)
            p_bg = {(ts[i], ts[i + 1]) for i in range(len(ts) - 1)}
            scores[pn] = sum(idf.get(t, 1.0) * (1.8 if t in q_set else 0.7) for t in (q_set | a_set) & t_set) + len(q_bg & p_bg) * 2.5 + len(q_set & part_head_toks[pn]) * 3.0
        best_n = max(scores, key=lambda pn: scores[pn])
        chosen_n = claimed_n if (claimed_n in scores and best_n != claimed_n and scores[best_n] < max(scores[claimed_n] * 1.12, scores[claimed_n] + 0.4)) else best_n

        p_match = part_by_n[chosen_n]
        sub_slices = by_part.get(chosen_n) or []
        best_sl = sub_slices[0] if sub_slices else None
        best_sc = -1.0
        for sl in sub_slices:
            st = _toks(sl["text"])
            s_bg = {(st[i], st[i + 1]) for i in range(len(st) - 1)}
            bonus = 0.0 if (sl["is_wrapper"] and len(sub_slices) > 1) else 0.3
            sc = sum(idf.get(t, 1.0) * (1.8 if t in q_set else 0.7) for t in (q_set | a_set) & set(st)) + len(q_bg & s_bg) * 2.5 + len(q_set & set(_toks(sl["heading"]))) * 3.5 + bonus
            if sc > best_sc:
                best_sc, best_sl = sc, sl

        orig_claim = it.get("original_grounded_in") or it.get("grounded_in") or ""
        it["grounded_in"] = str(p_match["field_id"])
        it["grounded_label"] = f"Part {chosen_n:02d}"
        it["grounded_heading"] = str(best_sl["heading"]) if best_sl else str(p_match.get("title") or "")
        it["grounded_href"] = f"#{best_sl['anchor_id']}" if best_sl else ""
        it["original_grounded_in"] = str(orig_claim)
        it["regounded"] = bool(claimed_n and claimed_n != chosen_n)
        out.append(it)
    return out


class _AuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_title = self.in_hidden = self.in_ld = self.in_faq_details = False
        self.title_buf: list[str] = []
        self.text_buf: list[str] = []
        self.ld_buf: list[str] = []
        self.ld_blocks: list[str] = []
        self.tag_stack: list[str] = []
        self.id_stack: list[tuple[str, set[str]]] = []
        self.seen_ids: set[str] = set()
        self.duplicate_ids: list[str] = []
        self.fragment_targets: list[str] = []
        self.has_meta_desc = self.has_twitter = False
        self.meta_description = ""
        self.canonical_url = ""
        self.og_props: set[str] = set()
        self.h1_count = self.invalid_nested_lists = self.empty_visual_slots = 0
        self.self_linking_ctas = self.images_missing_alt = self.faq_details_count = self.faq_grounding_links = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "").strip() for k, v in attrs}
        classes, eid = set(ad.get("class", "").split()), ad.get("id", "")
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
                self.in_ld, self.ld_buf = True, []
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


def _repair_internal_fragment_links(html_text: str, markdown_text: str = "") -> tuple[str, str]:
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


def _audit_html(html_text: str, markdown_text: str = "") -> dict:
    p = _AuditParser()
    p.feed(str(html_text or ""))
    p.close()
    visible = " ".join(p.text_buf)
    leaked_slots = sorted(set(re.findall(r"\bSlot:\s*[a-z]+_[a-z]+\b", visible)))
    leaked_field_ids = sorted(set(_LEAKED_FIELD_ID_RE.findall(visible)))
    unresolved_template_tokens = sorted(set(_TEMPLATE_TOKEN_RE.findall(visible)))
    duplicate_ids = sorted(p.duplicate_ids)
    broken_fragment_links = sorted(f for f in p.fragment_targets if f not in p.seen_ids)
    lowercase_uk = len(re.findall(r"\buk\b", visible))
    null_ld = 0
    for blk in p.ld_blocks:
        try:
            null_ld += _count_nulls(json.loads(blk.strip().replace("<\\/", "</")))
        except Exception:
            pass
    md_clean = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"<!--.*?-->", "", str(markdown_text or ""), flags=re.DOTALL))
    md_toks = Counter(_TOK_RE.findall(md_clean.lower()))
    total = sum(md_toks.values())
    if not total:
        parity = 1.0
    else:
        hc = re.sub(r"<(script|style|head)\b.*?</\1>", "", re.sub(r"<!--.*?-->", "", str(html_text or ""), flags=re.DOTALL), flags=re.DOTALL | re.I)
        ht = Counter(_TOK_RE.findall(html_lib.unescape(re.sub(r"<[^>]+>", " ", hc)).lower()))
        parity = round(sum(min(c, ht.get(k, 0)) for k, c in md_toks.items()) / total, 4)

    issues, warnings, score = [], [], 100
    title_txt = "".join(p.title_buf).strip()
    if title_txt and len(title_txt) > 60:
        warnings.append(f"Title length {len(title_txt)} > 60 chars; may truncate in SERPs.")
    if p.has_meta_desc:
        desc_len = len(p.meta_description.strip())
        if desc_len < 120 or desc_len > 160:
            warnings.append(f"Meta description length {desc_len} outside recommended 120-160 chars.")
    checks = [
        (not title_txt, "Missing <title>", 15),
        (not p.has_meta_desc, "Missing meta description", 10),
        (not {"og:title", "og:description"}.issubset(p.og_props), "Missing OpenGraph tags", 10),
        (not p.has_twitter, "Missing Twitter card tag", 5),
        (not p.ld_blocks, "Missing JSON-LD script", 10),
        (p.h1_count != 1, f"Expected 1 <h1>, found {p.h1_count}", 15),
        (bool(p.invalid_nested_lists), f"{p.invalid_nested_lists} invalid nested <ul>/<ol> directly inside <ul>/<ol>", 15),
        (bool(p.empty_visual_slots), f"{p.empty_visual_slots} empty aria-hidden visual-slot placeholder(s)", 15),
        (bool(leaked_slots), f"Leaked internal slot label(s): {leaked_slots}", 20),
        (bool(leaked_field_ids), f"Leaked internal column ID(s) in prose: {leaked_field_ids}", 20),
        (bool(unresolved_template_tokens), f"Unresolved template token(s) in prose: {unresolved_template_tokens}", 20),
        (bool(duplicate_ids), f"Duplicate DOM id(s): {duplicate_ids}", 10),
        (bool(broken_fragment_links), f"Broken internal fragment link(s): {broken_fragment_links}", 10),
        (bool(p.self_linking_ctas), f"{p.self_linking_ctas} self-linking CTA button(s)", 15),
        (bool(null_ld), f"{null_ld} null JSON-LD property value(s)", 20),
        (bool(lowercase_uk), f"{lowercase_uk} lowercase 'uk' token(s) in visible prose", 5),
        (bool(p.images_missing_alt), f"{p.images_missing_alt} image(s) missing alt text", 5),
        (bool(markdown_text and parity < 0.98), f"SSR token parity {parity} below 0.98", 10),
    ]
    for failed, msg, pen in checks:
        if failed:
            issues.append(msg)
            score -= pen
    try:
        host = (urllib.parse.urlsplit(str(p.canonical_url or "")).hostname or "").rstrip(".").lower()
    except ValueError:
        host = ""
    if host and any(host.endswith(s) for s in _STAGING_SUFFIXES):
        warnings.append("Canonical URL uses a staging/hosting domain (*.run.app); replace with your production domain before publishing.")

    return {
        "passed": not issues,
        "score_0_100": max(0, score),
        "canonical_url": p.canonical_url,
        "h1_count": p.h1_count,
        "invalid_nested_lists": p.invalid_nested_lists,
        "empty_visual_slots": p.empty_visual_slots,
        "leaked_slot_labels": leaked_slots,
        "leaked_field_ids": leaked_field_ids,
        "unresolved_template_tokens": unresolved_template_tokens,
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


class HTML5RenderNode(Component):
    display_name = "Clean HTML5 & Markdown Renderer"
    description = (
        "Standalone HTML5 SSR + Markdown renderer + deterministic HTML5 auditor "
        "(valid ToC nesting, full H2/H3 coverage, clean Offer Stack, #request-review form, clickable FAQ anchors, zero empty aria-hidden divs)."
    )
    icon = "layout-template"
    name = "HTML5RenderNode"

    inputs = [DataInput(name="upstream_data", display_name="Audited State", required=True)]
    outputs = [Output(display_name="Rendered State", name="render_out", method="render_page")]

    def render_page(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        fields = dict(state.get("fields") or {})
        brief = state.get("brief") if isinstance(state.get("brief"), dict) else {}

        manifest = brief.get("asset_manifest")
        if not isinstance(manifest, dict) and isinstance(brief.get("asset_manifest_json"), str) and brief["asset_manifest_json"].strip():
            try:
                parsed_m = json.loads(brief["asset_manifest_json"])
                if isinstance(parsed_m, dict):
                    manifest = parsed_m
            except Exception:
                manifest = {}
        if not isinstance(manifest, dict):
            manifest = state.get("asset_manifest") if isinstance(state.get("asset_manifest"), dict) else {}

        site_base_url = str(brief.get("site_base_url") or fields.get("L1-007") or "").strip().rstrip("/")
        analysis_date = str(brief.get("analysis_date") or "").strip()
        cta_url = str(brief.get("cta_url") or "").strip()
        enquiry_email = str(brief.get("enquiry_email") or "").strip()
        form_action_url = str(brief.get("form_action_url") or state.get("form_action_url") or "").strip()
        include_faq_schema = bool(brief.get("include_faq_schema", True))
        brand_name = str(brief.get("brand_name") or "").strip()

        seen_slugs: dict[str, int] = {}

        def _make_slug(text: str) -> str:
            plain = re.sub(r"[*_`]", "", str(text or "")).lower()
            plain = re.sub(r"[^\w\s\-]", "", plain)
            base_s = re.sub(r"\s+", "-", plain.strip()) or "section"
            cnt = seen_slugs.get(base_s, 0)
            seen_slugs[base_s] = cnt + 1
            return base_s if cnt == 0 else f"{base_s}-{cnt}"

        hero = fields.get("L3-904") if isinstance(fields.get("L3-904"), dict) else {}
        seo_title = _norm_acronyms(str(fields.get("L4-301") or hero.get("headline") or "Service Guide").strip())
        h1 = _norm_acronyms(str(hero.get("headline") or seo_title).strip())
        meta_desc = _norm_acronyms(str(fields.get("L4-302") or hero.get("subheadline") or "").strip())
        subhead = _norm_acronyms(str(hero.get("subheadline") or meta_desc).strip())
        slug = re.sub(r"[^a-z0-9]+", "-", str(fields.get("L4-303") or seo_title).lower()).strip("-") or "page"
        canonical = f"{site_base_url}/{slug}" if re.match(r"^https?://", site_base_url, re.I) else ""
        _make_slug(h1)
        _make_slug("Table of Contents")

        parts: list[dict] = []
        for fid, n, default_role in _PART_META:
            raw = str(fields.get(fid) or "").strip()
            if not raw:
                continue
            lines = raw.replace("\r\n", "\n").split("\n")
            title = default_role
            if lines and (hm0 := _HEADING_RE.match(lines[0].strip())):
                title = re.sub(r"^part\s*0?\d+\s*[:\u2013\u2014\-]\s*", "", hm0.group(2), flags=re.I).strip()
                lines = lines[1:]
            norm_title = _norm_acronyms(f"Part {n:02d}: {title}")
            body = _norm_acronyms("\n".join(lines).strip())
            full_md = f"## {norm_title}\n\n{body}\n"
            raw_heads: list[tuple[int, str]] = []
            in_fence = False
            for ln in full_md.splitlines():
                if ln.strip().startswith("```"):
                    in_fence = not in_fence
                    continue
                if not in_fence and not ln.lstrip().startswith(">") and (m := _HEADING_RE.match(ln.strip())):
                    raw_heads.append((len(m.group(1)), m.group(2).strip()))
            hids = [_make_slug(t) for _, t in raw_heads]
            parts.append({"n": n, "field_id": fid, "title": norm_title, "body_md": full_md, "headings": [(l, t, hid) for (l, t), hid in zip(raw_heads, hids)], "hids": hids, "visuals": []})

        by_n = {p["n"]: p for p in parts}
        hero_vis_md = hero_vis_html = hero_image_url = ""
        if isinstance(fields.get("L5-902"), dict) or "L5-902-hero" in manifest:
            items = list((fields.get("L5-902") or {}).get("items") or []) if isinstance(fields.get("L5-902"), dict) else []
            it0 = items[0] if items and isinstance(items[0], dict) else {}
            ov0 = manifest.get("L5-902-hero")
            merged_hero = {**it0, **ov0} if isinstance(ov0, dict) else it0
            hero_image_url = str(merged_hero.get("asset_url") or merged_hero.get("image_url") or merged_hero.get("url") or "").strip()
            hero_vis_md, hero_vis_html = _render_visual_slot("L5-902", "hero", "L5-902-hero", merged_hero)
        for fid, role, targets in (("L5-903", "editorial_illustration", (2, 3, 5)), ("L5-904", "infographic", (4, 2))):
            src_items = fields.get(fid).get("items") if isinstance(fields.get(fid), dict) else []
            clean_src = [it for it in (src_items or []) if isinstance(it, dict)]
            for idx, tgt_n in enumerate(targets):
                slot_id = f"{fid}-{idx + 1}"
                if idx < len(clean_src) or slot_id in manifest:
                    base_it = clean_src[idx] if idx < len(clean_src) else {}
                    ov = manifest.get(slot_id)
                    tgt = by_n.get(tgt_n)
                    if tgt:
                        tgt["visuals"].append(_render_visual_slot(fid, role, slot_id, {**base_it, **ov} if isinstance(ov, dict) else base_it))

        offer_md, _ = _format_offer_stack(fields.get("L3-905"))
        offer_id = _make_slug("Conversion Offer Stack") if offer_md else ""
        cta_label = _norm_acronyms(str(hero.get("primary_cta") if isinstance(hero.get("primary_cta"), str) else ((hero.get("primary_cta") or {}).get("copy") or (hero.get("primary_cta") or {}).get("label") or "")).strip())
        explicit_cta = str(cta_url or hero.get("cta_url") or "").strip()
        if explicit_cta and re.match(r"^(https?://|mailto:|tel:|/)", explicit_cta, re.I):
            cta_href, has_form, enquiry_id, enquiry_title = explicit_cta, False, "", ""
        elif enquiry_email and "@" in enquiry_email:
            cta_href, has_form, enquiry_id, enquiry_title = f"mailto:{enquiry_email}", False, "", ""
        else:
            enquiry_id = _make_slug("Request Review")
            enquiry_title = f"Next Step: {cta_label or 'Submit Your Enquiry'}"
            cta_href, has_form = f"#{enquiry_id}", True

        raw_faqs = (fields.get("L4-907") or {}).get("items", []) if isinstance(fields.get("L4-907"), dict) else []
        faqs = _reground_faqs(raw_faqs, parts)
        faq_id = _make_slug("Frequently Asked Questions") if faqs else ""
        for f_it in faqs:
            f_it["id"] = _make_slug(f_it["question"])

        json_ld = _build_json_ld(fields.get("L4-910"), title=seo_title, description=meta_desc, canonical=canonical, analysis_date=analysis_date, faq_items=faqs, include_faq=include_faq_schema, brand_name=brand_name, hero_image_url=hero_image_url)

        toc_entries: list[tuple[int, str, str]] = []
        for p in parts:
            for k, (_lvl, txt, hid) in enumerate(p["headings"]):
                toc_entries.append((1 if k == 0 else 2, txt, hid))
            if p["n"] == 3 and offer_id:
                toc_entries.append((1, "Conversion Offer Stack", offer_id))
        if has_form:
            toc_entries.append((1, enquiry_title, enquiry_id))
        if faq_id:
            toc_entries.append((1, "Frequently Asked Questions", faq_id))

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
                g_txt = f"{fq.get('grounded_label', '')} \u2014 {fq['grounded_heading']}" if fq.get("grounded_heading") else str(fq.get("grounded_label") or "Article")
                md_lines += [f"### {fq['question']}", "", fq["answer"], "", f"*Grounded in [{g_txt}]({fq.get('grounded_href') or '#'}).*", ""]
        md_out = re.sub(r"\n{3,}", "\n\n", "\n".join(md_lines)).strip() + "\n"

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
        body_html = ['<header class="hero">', f"<h1>{_inline(h1)}</h1>"]
        if hero_vis_html:
            body_html.append(hero_vis_html)
        if subhead:
            body_html.append(f"<p><strong>{_inline(subhead)}</strong></p>")
        if cta_label:
            body_html.append(f'<aside class="cta-card"><a class="cta-button" href="{_esc(_safe_href(cta_href))}">{_inline(cta_label)}</a></aside>')
        body_html.append("</header>")
        body_html += toc_html + ["<main>", "<article>"]
        for p in parts:
            body_html.append("<section>\n" + _md_to_html(p["body_md"], p["hids"]) + "\n" + "\n".join(vh for _, vh in p["visuals"]) + "\n</section>")
            if p["n"] == 3 and offer_md:
                body_html.append(f'<section class="offer-stack">\n{_md_to_html(offer_md, [offer_id])}\n</section>')
        if has_form:
            form_tag = (
                f'<form class="enquiry-form" method="post" action="{_esc(form_action_url)}">'
                if (form_action_url and re.match(r"^(https?://|/)", form_action_url, re.I))
                else '<form class="enquiry-form" method="post" action="" data-endpoint-status="connect-cms-form-endpoint">'
            )
            body_html.append(
                f'<section id="{_esc(enquiry_id)}" class="enquiry-section">'
                f"<h2>{_esc(enquiry_title)}</h2>"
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
                g_txt = f"{fq.get('grounded_label', '')} \u2014 {fq['grounded_heading']}" if fq.get("grounded_heading") else str(fq.get("grounded_label") or "Article")
                faq_html.append(
                    f'<details id="{_esc(fq["id"])}"><summary>{_esc(fq["question"])}</summary>'
                    f"{_md_to_html(fq['answer'])}"
                    f'<p><em>Grounded in <a href="{_esc(fq.get("grounded_href") or "#")}">{_esc(g_txt)}</a>.</em></p></details>'
                )
            faq_html.append("</section>")
            body_html.append("\n".join(faq_html))
        body_html += ["</article>", "</main>", "</body>", "</html>"]
        html_out = "\n".join(head + body_html) + "\n"
        html_out, md_out = _repair_internal_fragment_links(html_out, md_out)

        rendered = {"markdown": md_out, "html": html_out, "faqs": faqs, "json_ld": json_ld, "canonical_url": canonical}
        state["render_requested"] = True
        state["rendered"] = rendered
        state["html_audit"] = _audit_html(html_out, md_out)
        return Data(data=state)
