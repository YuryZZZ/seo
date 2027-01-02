import json
import re
from langflow.custom import Component
from langflow.io import BoolInput, MultilineInput, Output, StrInput
from langflow.schema import Data


class BriefIntakeNode(Component):
    display_name = "Brief Intake — Universal Webpage"
    description = (
        "Entry node for any webpage kind (service, pricing, about, blog, technical, hybrid, or custom). "
        "Normalizes inputs and enforces consistent engagement flow rules across all 10 downstream flows."
    )
    icon = "file-text"
    name = "BriefIntakeNode"

    inputs = [
        StrInput(name="webpage_kind", display_name="Webpage Kind", value="Main Service & Pricing Page"),
        StrInput(name="keyword", display_name="Primary Keyword", value=""),
        StrInput(name="location", display_name="Location / Market", value="United Kingdom"),
        StrInput(name="site_base_url", display_name="Site Base URL (Production Domain)", value=""),
        StrInput(name="brand_name", display_name="Brand Name", value=""),
        MultilineInput(name="site_description", display_name="Overall Site Description", value=""),
        MultilineInput(name="topic", display_name="Topics Covered", value=""),
        StrInput(name="desired_outcome", display_name="Desired Outcome / CTA Goal", value=""),
        MultilineInput(name="source_text", display_name="Source Brief / Scope Notes", value=""),
        StrInput(name="cta_url", display_name="Optional CTA URL", value="", required=False),
        StrInput(name="enquiry_email", display_name="Optional Enquiry Email", value="", required=False),
        StrInput(name="form_action_url", display_name="Optional Form Action URL (POST)", value="", required=False),
        MultilineInput(
            name="asset_manifest_json",
            display_name="Optional Image Asset Manifest JSON (slot_id -> {url, alt_text, width, height})",
            value="",
            required=False,
        ),
        MultilineInput(
            name="engagement_flow_rule",
            display_name="Engagement & Fee-Step Rule",
            value="Initial confidential enquiry and written fee proposal are provided free of charge before any paid Tier 1 work begins.",
            required=False,
        ),
        StrInput(name="analysis_date", display_name="Analysis Date (ISO YYYY-MM-DD)", value="2027-01-01", required=False),
        BoolInput(name="include_faq_schema", display_name="Emit FAQPage JSON-LD Schema", value=True),
        BoolInput(name="dry_run", display_name="Dry Run (Offline)", value=False),
    ]

    outputs = [Output(display_name="Brief Context", name="context_out", method="build_context")]

    def build_context(self) -> Data:
        raw_kind = re.sub(r"\s+", " ", str(self.webpage_kind or "")).strip() or "main_service_page"
        norm = re.sub(r"[^a-z0-9]+", "_", raw_kind.lower()).strip("_")
        if "main_service" in norm or "service_pricing" in norm:
            archetype = "main_service_page"
        elif any(k in norm for k in ("informational", "blog", "glossary", "faq")) and "deep_dive" not in norm:
            archetype = "informational_blog"
        elif any(k in norm for k in ("pricing", "product", "sales", "landing", "comparison", "course", "event")):
            archetype = "landing_page_sales"
        elif any(k in norm for k in ("technical", "whitepaper", "api", "changelog", "spec")):
            archetype = "technical_deep_dive"
        elif any(k in norm for k in ("guide", "case_study", "article")):
            archetype = "informational_blog"
        else:
            archetype = "main_service_page"

        raw_manifest = str(self.asset_manifest_json or "").strip()
        asset_manifest: dict = {}
        if raw_manifest:
            try:
                parsed_m = json.loads(raw_manifest)
                if isinstance(parsed_m, dict):
                    asset_manifest = parsed_m
            except Exception:
                asset_manifest = {}

        site_url = str(self.site_base_url or "").strip().rstrip("/")
        kw = str(self.keyword or "").strip()
        loc = str(self.location or "Global").strip()
        brief_dict = {
            "webpage_kind": raw_kind,
            "content_type_profile": archetype,
            "main_keyword": kw,
            "target_market": loc,
            "site_base_url": site_url,
            "brand_name": str(self.brand_name or "").strip(),
            "overall_site_description": str(self.site_description or "").strip(),
            "topics": [t.strip() for t in re.split(r"[,;\n]+", str(self.topic or "")) if t.strip()],
            "desired_outcome": str(self.desired_outcome or "").strip(),
            "source_text": str(self.source_text or "").strip(),
            "cta_url": str(self.cta_url or "").strip(),
            "enquiry_email": str(self.enquiry_email or "").strip(),
            "form_action_url": str(self.form_action_url or "").strip(),
            "asset_manifest": asset_manifest,
            "engagement_flow_rule": str(self.engagement_flow_rule or "").strip(),
            "analysis_date": str(self.analysis_date or "").strip(),
            "include_faq_schema": bool(self.include_faq_schema),
            "dry_run": bool(self.dry_run),
        }
        fields = {
            "L1-000": brief_dict,
            "L1-903": brief_dict["overall_site_description"],
            "L1-901": archetype,
            "L1-001": kw,
            "L1-904": json.dumps({"topics": brief_dict["topics"], "desired_outcome": brief_dict["desired_outcome"]}, ensure_ascii=False),
            "L1-002": loc,
            "L1-007": site_url,
        }
        return Data(data={"brief": brief_dict, "fields": fields, "dry_run": bool(self.dry_run)})
