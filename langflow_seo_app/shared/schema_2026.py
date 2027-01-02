"""Zero-null JSON-LD @graph builder, Organization author linker, and optional FAQPage emitter."""
from __future__ import annotations

import json
import re
from typing import Any

from .text_hygiene import normalize_acronym_casing

_PLACEHOLDER_URL_RE = re.compile(
    r"^https?://(?:www\.)?(?:example\.com|example\.org|example\.net)(?P<path>/[^#]*)?(?P<frag>#.*)?$",
    re.IGNORECASE,
)


def strip_nulls_and_empties(node: Any) -> Any:
    """Recursively remove None values and empty strings/lists/dicts."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for k, v in node.items():
            if v is None or v == "":
                continue
            cv = strip_nulls_and_empties(v)
            if cv is None or cv == "" or cv == [] or cv == {}:
                continue
            out[k] = cv
        return out
    if isinstance(node, list):
        items = [strip_nulls_and_empties(el) for el in node if el is not None]
        return [el for el in items if el is not None and el != "" and el != [] and el != {}]
    return node


def count_null_values(node: Any) -> int:
    """Count explicit JSON null values anywhere inside a parsed JSON-LD object."""
    if node is None:
        return 1
    if isinstance(node, dict):
        return sum(count_null_values(v) for v in node.values())
    if isinstance(node, list):
        return sum(count_null_values(el) for el in node)
    return 0


def _rewrite_placeholder_urls(node: Any, canonical: str) -> Any:
    if not canonical or "://" not in canonical:
        return node
    scheme_rest = canonical.split("://", 1)
    origin = f"{scheme_rest[0]}://{scheme_rest[1].split('/', 1)[0]}"

    def _walk(v: Any) -> Any:
        if isinstance(v, str):
            m = _PLACEHOLDER_URL_RE.match(v.strip())
            if not m:
                return v
            path = m.group("path") or ""
            frag = m.group("frag") or ""
            if path in ("", "/") and (not frag or frag.lower() in ("#organization", "#website", "#org", "#publisher")):
                return origin.rstrip("/") + ("/" if frag else "") + frag
            return canonical + frag
        if isinstance(v, list):
            return [_walk(x) for x in v]
        if isinstance(v, dict):
            return {k: _walk(val) for k, val in v.items()}
        return v

    return _walk(node)


def build_clean_json_ld(
    raw_l4_910: Any,
    *,
    title: str,
    description: str,
    canonical: str,
    analysis_date: str = "",
    faq_items: list[dict[str, Any]] | None = None,
    include_faq_schema: bool = True,
    brand_name: str = "",
    hero_image_url: str = "",
) -> dict[str, Any]:
    """Compile a valid, zero-null JSON-LD @graph with optional FAQPage markup."""
    candidate: Any = None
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
        graph_nodes: list[dict[str, Any]] = []
        if brand_name or canonical:
            org_node: dict[str, Any] = {
                "@type": "Organization",
                "@id": f"{canonical.split('://', 1)[0]}://{canonical.split('://', 1)[1].split('/', 1)[0]}/#organization"
                if "://" in canonical
                else "#organization",
                "name": brand_name or title,
            }
            if "://" in canonical:
                org_node["url"] = f"{canonical.split('://', 1)[0]}://{canonical.split('://', 1)[1].split('/', 1)[0]}"
            graph_nodes.append(org_node)
        wp: dict[str, Any] = {
            "@type": "WebPage",
            "name": normalize_acronym_casing(title),
            "description": normalize_acronym_casing(description),
            "inLanguage": "en-GB",
        }
        if canonical:
            wp["@id"] = f"{canonical}#webpage"
            wp["url"] = canonical
        graph_nodes.append(wp)
        candidate = {"@context": "https://schema.org", "@graph": graph_nodes}

    candidate = _rewrite_placeholder_urls(candidate, canonical)
    # Always drop any pre-existing FAQPage before conditionally emitting canonical FAQPage from L4-907
    cleaned = strip_nulls_and_empties(candidate)
    if not isinstance(cleaned, dict):
        cleaned = {"@context": "https://schema.org", "@graph": []}
    cleaned.setdefault("@context", "https://schema.org")
    raw_graph = cleaned.get("@graph") if isinstance(cleaned.get("@graph"), list) else []
    graph = [
        n for n in raw_graph
        if isinstance(n, dict) and "FAQPage" not in ([n.get("@type")] if isinstance(n.get("@type"), str) else list(n.get("@type") or []))
    ]
    org_id = ""
    for node in graph:
        t = node.get("@type")
        types = [t] if isinstance(t, str) else list(t or [])
        if "Organization" in types and node.get("@id"):
            org_id = str(node["@id"])
            break

    iso_date = str(analysis_date or "").strip()
    has_iso_date = bool(re.match(r"^\d{4}-\d{2}-\d{2}", iso_date))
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
            if has_iso_date:
                node.setdefault("datePublished", iso_date)
                node.setdefault("dateModified", iso_date)
            if has_hero_img:
                node["primaryImageOfPage"] = {"@id": img_id}
                node["image"] = {"@id": img_id}
        if isinstance(node.get("keywords"), list):
            node["keywords"] = [
                normalize_acronym_casing(k) if isinstance(k, str) else k
                for k in node["keywords"]
            ]

    if has_hero_img:
        existing_img = next((n for n in graph if n.get("@id") == img_id), None)
        if existing_img is not None:
            existing_img.setdefault("@type", "ImageObject")
            existing_img["url"] = hero_url
        else:
            graph.append({"@type": "ImageObject", "@id": img_id, "url": hero_url})

    if include_faq_schema and faq_items:
        entities = [
            {
                "@type": "Question",
                "name": normalize_acronym_casing(str(it["question"]).strip()),
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": normalize_acronym_casing(str(it["answer"]).strip()),
                },
            }
            for it in faq_items
            if isinstance(it, dict) and it.get("question") and it.get("answer")
        ]
        if entities:
            graph.append(
                {
                    "@type": "FAQPage",
                    "@id": f"{canonical}#faq" if canonical else "#faq",
                    "mainEntity": entities,
                }
            )
    cleaned["@graph"] = graph
    return cleaned


def validate_json_ld_graph(graph_or_html: Any, *, allow_faq_schema: bool = True) -> dict[str, Any]:
    """Validate JSON-LD @context, @type, @id, optional FAQPage policy, and zero null values."""
    graphs: list[Any] = []
    issues: list[str] = []
    if isinstance(graph_or_html, dict):
        graphs.append(graph_or_html)
    elif isinstance(graph_or_html, str):
        blocks = re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            graph_or_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        raw_candidates = blocks if blocks else [graph_or_html]
        for blk in raw_candidates:
            try:
                graphs.append(json.loads(blk.strip().replace("<\\/", "</")))
            except Exception as exc:
                issues.append(f"Invalid JSON-LD block: {exc}")
    else:
        issues.append("Unsupported JSON-LD input type.")

    nodes: list[dict[str, Any]] = []
    has_ctx = False
    for g in graphs:
        if isinstance(g, dict):
            if "schema.org" in str(g.get("@context") or "").lower():
                has_ctx = True
            if isinstance(g.get("@graph"), list):
                nodes.extend(n for n in g["@graph"] if isinstance(n, dict))
            elif "@type" in g:
                nodes.append(g)

    null_count = sum(count_null_values(g) for g in graphs)
    missing_type = sum(1 for n in nodes if not n.get("@type"))
    missing_id = sum(1 for n in nodes if not n.get("@id"))
    entity_types: list[str] = []
    for n in nodes:
        t = n.get("@type")
        for tv in ([t] if isinstance(t, str) else list(t or [])):
            if tv not in entity_types:
                entity_types.append(str(tv))
    if not nodes:
        issues.append("No JSON-LD @graph nodes found.")
    if not has_ctx:
        issues.append("Missing https://schema.org @context.")
    if null_count > 0:
        issues.append(f"{null_count} null JSON-LD property value(s) found.")
    if missing_type > 0:
        issues.append(f"{missing_type} node(s) missing @type.")
    if not allow_faq_schema and "FAQPage" in entity_types:
        issues.append("FAQPage schema present while allow_faq_schema=False.")
    return {
        "passed": not issues,
        "node_count": len(nodes),
        "entity_types": entity_types,
        "missing_id_count": missing_id,
        "null_value_count": null_count,
        "has_faq_page": "FAQPage" in entity_types,
        "issues": issues,
    }
