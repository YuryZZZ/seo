import base64
import json
import re
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, MultilineInput, Output
from langflow.schema import Data


class SchemaGraphNode(Component):
    display_name = "Zero-Null JSON-LD Schema Graph"
    description = (
        "Builds and sanitizes the 2026 JSON-LD @graph (Organization, Service, WebPage, Article, BreadcrumbList, "
        "optional FAQPage) with zero null values, Organization author link, and ISO dates."
    )
    icon = "code-2"
    name = "SchemaGraphNode"

    inputs = [
        DataInput(name="upstream_data", display_name="Upstream State", required=False),
        MultilineInput(
            name="upstream_state_json",
            display_name="Optional Upstream State JSON (Remote Chaining)",
            value="",
            required=False,
        ),
        BoolInput(name="include_faq_schema", display_name="Include FAQPage JSON-LD", value=True),
    ]
    outputs = [Output(display_name="Schema State", name="schema_out", method="build_schema")]

    def _strip_nulls(self, obj):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if v is None or v == "":
                    continue
                cv = self._strip_nulls(v)
                if cv is None or cv == "" or cv == [] or cv == {}:
                    continue
                out[k] = cv
            return out
        if isinstance(obj, list):
            return [cv for x in obj if x is not None and (cv := self._strip_nulls(x)) not in (None, "", [], {})]
        return obj

    def _resolve_state(self) -> dict:
        raw = self.upstream_data.data if hasattr(self.upstream_data, "data") else self.upstream_data
        state = dict(raw) if isinstance(raw, dict) else {}
        if not state:
            raw_json = str(getattr(self, "upstream_state_json", "") or "").strip()
            if raw_json:
                try:
                    decoded = base64.b64decode(raw_json[4:]).decode("utf-8") if raw_json.startswith("b64:") else raw_json
                    parsed = json.loads(decoded, strict=False)
                    if isinstance(parsed, dict):
                        state = parsed
                except Exception:
                    pass
        return state

    def build_schema(self) -> Data:
        state = self._resolve_state()
        fields = dict(state.get("fields") or {})
        brief = state.get("brief") or {}
        base = str(brief.get("site_base_url") or fields.get("L1-007") or "").strip().rstrip("/")
        slug = re.sub(r"[^a-z0-9]+", "-", str(fields.get("L4-303") or brief.get("main_keyword") or "page").lower()).strip("-")
        canonical = f"{base}/{slug}" if re.match(r"^https?://", base, re.I) else ""
        org_id = f"{base}/#organization" if base else "#organization"
        brand = str(brief.get("brand_name") or brief.get("main_keyword") or "Practice").strip()
        iso_date = str(brief.get("analysis_date") or "").strip()
        title = str(fields.get("L4-301") or brand).strip()
        desc = str(fields.get("L4-302") or brief.get("overall_site_description") or "").strip()

        existing = fields.get("L4-910") if isinstance(fields.get("L4-910"), dict) else {}
        if isinstance(existing.get("json_ld"), dict) and isinstance(existing["json_ld"].get("@graph"), list):
            graph_obj = self._strip_nulls(existing["json_ld"])
        else:
            nodes = [
                {"@type": "Organization", "@id": org_id, "name": brand, "url": base or None, "description": brief.get("overall_site_description") or None},
                {"@type": "Service", "@id": f"{base}/#service" if base else "#service", "name": title, "provider": {"@id": org_id}, "areaServed": brief.get("target_market") or "United Kingdom"},
                {"@type": "WebPage", "@id": f"{canonical}#webpage" if canonical else "#webpage", "url": canonical or None, "name": title, "description": desc, "publisher": {"@id": org_id}, "author": {"@id": org_id}, "datePublished": iso_date or None, "dateModified": iso_date or None},
                {"@type": "Article", "@id": f"{canonical}#article" if canonical else "#article", "headline": title, "description": desc, "publisher": {"@id": org_id}, "author": {"@id": org_id}, "datePublished": iso_date or None, "dateModified": iso_date or None},
                {"@type": "BreadcrumbList", "@id": f"{canonical}#breadcrumb" if canonical else "#breadcrumb", "itemListElement": [{"@type": "ListItem", "position": 1, "name": "Home", "item": base or None}, {"@type": "ListItem", "position": 2, "name": title, "item": canonical or None}]},
            ]
            graph_obj = self._strip_nulls({"@context": "https://schema.org", "@graph": nodes})

        include_faq = bool(self.include_faq_schema and brief.get("include_faq_schema", True))
        if include_faq:
            faqs = (fields.get("L4-907") or {}).get("items", []) if isinstance(fields.get("L4-907"), dict) else []
            entities = [
                {"@type": "Question", "name": str(it["question"]).strip(), "acceptedAnswer": {"@type": "Answer", "text": str(it["answer"]).strip()}}
                for it in faqs
                if isinstance(it, dict) and it.get("question") and it.get("answer")
            ]
            if entities:
                g = [n for n in graph_obj.get("@graph", []) if isinstance(n, dict) and n.get("@type") != "FAQPage"]
                g.append({"@type": "FAQPage", "@id": f"{canonical}#faq" if canonical else "#faq", "mainEntity": entities})
                graph_obj["@graph"] = g

        fields["L4-910"] = {"summary": f"Zero-null JSON-LD @graph ({len(graph_obj.get('@graph', []))} nodes).", "json_ld": graph_obj}
        state["fields"] = fields
        state["include_faq_schema"] = include_faq
        return Data(data=state)
