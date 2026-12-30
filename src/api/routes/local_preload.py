"""Local Read-Only Preload & Deterministic Blueprint Router for Costs & Contracts (TASK-149).

Exposes strictly offline, zero-DB, zero-GCP, zero-paid-API endpoints backed directly by
``FullScaleCostContractsBuilder`` metadata and optional local ``output/full_scale/summary.json``:
- ``GET  /api/v1/local/preload/costs-contracts``
- ``POST /api/v1/local/preload/costs-contracts/blueprint``
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.content_utils import slugify
from src.full_scale_cost_contracts import FullScaleCostContractsBuilder

router = APIRouter(prefix="/api/v1/local/preload", tags=["local-preload"])

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FULL_SCALE_SUMMARY_PATH = _REPO_ROOT / "output" / "full_scale" / "summary.json"

DEFAULT_PRESET_ID = "costs_contracts_uk"
DEFAULT_PRESET_NAME = "Costs & Contracts UK"
DEFAULT_COSTS_CONTRACTS_DOMAIN = "costs-and-contracts-30591337479.europe-west2.run.app"
DEFAULT_LOCATION = "United Kingdom"
DEFAULT_COUNTRY = "gb"
DEFAULT_LANGUAGE = "en"
DEFAULT_PILLAR_SLUG = "/resources/costs-contracts/"
DEFAULT_SEED_KEYWORDS: tuple[str, ...] = (
    "uk construction adjudication costs",
    "jct contract payment notice",
    "construction final account dispute uk",
)

_CLAUSE_FAMILY_LABELS: Dict[str, str] = {
    "termination": "Termination & Exit Rights",
    "liability_indemnity": "Liability & Indemnity",
    "renewal_pricing": "Renewal & Pricing Uplifts",
    "data_privacy_security": "Data Privacy & Security",
    "sla_service_levels": "SLA & Service Levels",
    "audit_compliance": "Audit & Compliance",
    "ip_licensing": "IP & Licensing",
    "jurisdiction_dispute": "Jurisdiction & Dispute Resolution",
}

_PAGE_TYPE_LABELS: Dict[str, str] = {
    "overview": "Overview",
    "pricing": "Pricing & Cost Breakdown",
    "contract_terms": "Contract Terms",
    "compliance": "Compliance Guide",
    "risk": "Risk Assessment",
    "sla": "SLA Standards",
    "implementation": "Implementation Playbook",
    "roi": "ROI & Commercial Value",
    "faq": "FAQ",
    "comparison": "Comparison Guide",
}

_PAGE_TYPE_SCHEMAS: Dict[str, List[str]] = {
    "overview": ["WebPage", "Service", "BreadcrumbList", "Organization"],
    "pricing": ["Service", "Offer", "WebPage", "BreadcrumbList"],
    "contract_terms": ["Article", "Service", "FAQPage", "BreadcrumbList"],
    "compliance": ["Article", "WebPage", "FAQPage", "BreadcrumbList"],
    "risk": ["Article", "WebPage", "BreadcrumbList"],
    "sla": ["Service", "Article", "WebPage", "BreadcrumbList"],
    "implementation": ["HowTo", "Article", "WebPage", "BreadcrumbList"],
    "roi": ["Article", "Service", "WebPage", "BreadcrumbList"],
    "faq": ["FAQPage", "WebPage", "BreadcrumbList", "Organization"],
    "comparison": ["Article", "ItemList", "WebPage", "BreadcrumbList"],
}

_PAGE_TYPE_WATERFALL_ARCHETYPE: Dict[str, str] = {
    "overview": "main_service_page",
    "pricing": "landing_page_sales",
    "contract_terms": "main_service_page",
    "compliance": "technical_deep_dive",
    "risk": "technical_deep_dive",
    "sla": "main_service_page",
    "implementation": "main_service_page",
    "roi": "landing_page_sales",
    "faq": "informational_blog",
    "comparison": "informational_blog",
}

_PAGE_TYPE_WORD_COUNT: Dict[str, int] = {
    "overview": 1400,
    "pricing": 1200,
    "contract_terms": 1800,
    "compliance": 1600,
    "risk": 1500,
    "sla": 1300,
    "implementation": 1500,
    "roi": 1200,
    "faq": 1100,
    "comparison": 1600,
}

_DOMAIN_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::\d{1,5})?$")


class CostsContractsBlueprintRequest(BaseModel):
    """Request payload for deterministic Costs & Contracts local SEO/GEO page blueprints."""

    clause_family: str = Field(
        ...,
        description="Clause family ID from FullScaleCostContractsBuilder.CLAUSE_FAMILIES",
    )
    page_type: str = Field(
        ...,
        description="Service child page type from FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES",
    )
    location: str = Field(
        default=DEFAULT_LOCATION,
        description="Target geographic market (defaults to United Kingdom)",
    )
    own_domain: Optional[str] = Field(
        default=None,
        description="Optional target domain override (defaults to preloaded Costs & Contracts domain)",
    )


def _humanize_identifier(identifier: str) -> str:
    return identifier.replace("_", " ").replace("-", " ").strip().title()


def _normalize_domain(own_domain: Optional[str]) -> str:
    raw = (own_domain or "").strip()
    if not raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return DEFAULT_COSTS_CONTRACTS_DOMAIN
    candidate = raw
    if "://" in candidate:
        try:
            parsed = urlparse(candidate)
            _ = parsed.port
        except ValueError:
            return DEFAULT_COSTS_CONTRACTS_DOMAIN
        candidate = (parsed.netloc or "").strip()
    else:
        candidate = candidate.split("/", 1)[0].strip()
    candidate = candidate.lower().rstrip(".")
    if not candidate or not _DOMAIN_PATTERN.fullmatch(candidate):
        return DEFAULT_COSTS_CONTRACTS_DOMAIN
    if ":" in candidate:
        try:
            port_val = int(candidate.rsplit(":", 1)[1])
        except ValueError:
            return DEFAULT_COSTS_CONTRACTS_DOMAIN
        if not (1 <= port_val <= 65535):
            return DEFAULT_COSTS_CONTRACTS_DOMAIN
    return candidate


def _normalize_location(location: Optional[str]) -> str:
    cleaned = (location or "").strip()
    return cleaned or DEFAULT_LOCATION


def _load_summary_artifact(summary_path: Optional[Path] = None) -> Dict[str, Any]:
    target = summary_path if summary_path is not None else _FULL_SCALE_SUMMARY_PATH
    artifact: Dict[str, Any] = {
        "present": False,
        "status": "not_generated",
        "path": "output/full_scale/summary.json",
        "data": None,
    }
    if target.is_file():
        artifact["present"] = True
        try:
            artifact["data"] = json.loads(target.read_text(encoding="utf-8"))
            artifact["status"] = "loaded"
        except (OSError, json.JSONDecodeError):
            artifact["status"] = "invalid_json"
            artifact["error"] = "invalid_json"
    return artifact


def build_costs_contracts_preload(summary_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return structured preloaded Costs & Contracts SEO research metadata (offline/local)."""
    clause_families: List[Dict[str, Any]] = [
        {
            "id": family_id,
            "label": _CLAUSE_FAMILY_LABELS.get(family_id, _humanize_identifier(family_id)),
            "description": meta["description"],
            "signals": sorted(meta["signals"]),
            "signal_count": len(meta["signals"]),
        }
        for family_id, meta in FullScaleCostContractsBuilder.CLAUSE_FAMILIES.items()
    ]
    service_child_page_types = list(FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES)
    blueprint_matrix_count = len(clause_families) * len(service_child_page_types)

    return {
        "status": "ok",
        "mode": "local",
        "preset": {
            "id": DEFAULT_PRESET_ID,
            "name": DEFAULT_PRESET_NAME,
            "domain": DEFAULT_COSTS_CONTRACTS_DOMAIN,
            "base_url": f"https://{DEFAULT_COSTS_CONTRACTS_DOMAIN}",
            "pillar_slug": DEFAULT_PILLAR_SLUG,
            "location": DEFAULT_LOCATION,
            "country": DEFAULT_COUNTRY,
            "language": DEFAULT_LANGUAGE,
            "vertical": "uk_construction_commercial_advisory",
            "seed_keywords": list(DEFAULT_SEED_KEYWORDS),
        },
        "target_domain": DEFAULT_COSTS_CONTRACTS_DOMAIN,
        "clause_families": clause_families,
        "service_child_page_types": service_child_page_types,
        "blueprint_matrix_count": blueprint_matrix_count,
        "counts": {
            "clause_families": len(clause_families),
            "service_child_page_types": len(service_child_page_types),
            "total_clause_signals": sum(item["signal_count"] for item in clause_families),
            "blueprint_matrix_count": blueprint_matrix_count,
        },
        "summary_artifact": _load_summary_artifact(summary_path),
        "blueprint_endpoint": "/api/v1/local/preload/costs-contracts/blueprint",
    }


def _build_internal_links(
    clause_family: str,
    clause_slug: str,
    clause_label: str,
    page_type: str,
    slug: str,
) -> List[Dict[str, str]]:
    links: List[Dict[str, str]] = [
        {
            "from": slug,
            "to": DEFAULT_PILLAR_SLUG,
            "anchor": "Costs & Contracts Resource Hub",
            "relation": "child_to_pillar",
        }
    ]

    overview_slug = f"{DEFAULT_PILLAR_SLUG}{clause_slug}/overview/"
    if page_type != "overview":
        links.append(
            {
                "from": slug,
                "to": overview_slug,
                "anchor": f"{clause_label} Overview",
                "relation": "child_to_clause_hub",
            }
        )

    sibling_order = ["contract_terms", "pricing", "risk", "compliance", "faq"]
    for sibling in sibling_order:
        if sibling == page_type or sibling not in FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES:
            continue
        sibling_slug = f"{DEFAULT_PILLAR_SLUG}{clause_slug}/{sibling.replace('_', '-')}/"
        sibling_label = _PAGE_TYPE_LABELS.get(sibling, _humanize_identifier(sibling))
        links.append(
            {
                "from": slug,
                "to": sibling_slug,
                "anchor": f"{clause_label} {sibling_label}",
                "relation": "sibling_child_page",
            }
        )
        if len(links) >= 5:
            break

    all_families = list(FullScaleCostContractsBuilder.CLAUSE_FAMILIES.keys())
    idx = all_families.index(clause_family)
    next_family = all_families[(idx + 1) % len(all_families)]
    if next_family != clause_family:
        next_slug = slugify(next_family.replace("_", " "))
        next_label = _CLAUSE_FAMILY_LABELS.get(next_family, _humanize_identifier(next_family))
        links.append(
            {
                "from": slug,
                "to": f"{DEFAULT_PILLAR_SLUG}{next_slug}/overview/",
                "anchor": f"Related Clause Guide: {next_label}",
                "relation": "related_clause_family",
            }
        )

    return links


def build_costs_contracts_blueprint(
    clause_family: str,
    page_type: str,
    location: str = DEFAULT_LOCATION,
    own_domain: Optional[str] = None,
) -> Dict[str, Any]:
    """Deterministically build a local SEO/GEO page brief & Waterfall v2 payload template."""
    normalized_clause = (clause_family or "").strip()
    normalized_page_type = (page_type or "").strip()

    valid_clause_families = list(FullScaleCostContractsBuilder.CLAUSE_FAMILIES.keys())
    valid_page_types = list(FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES)

    validation_errors: List[Dict[str, Any]] = []
    if normalized_clause not in FullScaleCostContractsBuilder.CLAUSE_FAMILIES:
        validation_errors.append(
            {
                "field": "clause_family",
                "received": clause_family,
                "message": f"Unknown clause_family '{clause_family}'.",
                "valid_choices": valid_clause_families,
            }
        )
    if normalized_page_type not in FullScaleCostContractsBuilder.SERVICE_CHILD_PAGE_TYPES:
        validation_errors.append(
            {
                "field": "page_type",
                "received": page_type,
                "message": f"Unknown page_type '{page_type}'.",
                "valid_choices": valid_page_types,
            }
        )

    if validation_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Invalid Costs & Contracts blueprint parameters.",
                "errors": validation_errors,
                "valid_clause_families": valid_clause_families,
                "valid_page_types": valid_page_types,
            },
        )

    family_meta = FullScaleCostContractsBuilder.CLAUSE_FAMILIES[normalized_clause]
    clause_signals = sorted(family_meta["signals"])
    clause_description = family_meta["description"]
    clause_label = _CLAUSE_FAMILY_LABELS.get(normalized_clause, _humanize_identifier(normalized_clause))
    page_type_label = _PAGE_TYPE_LABELS.get(normalized_page_type, _humanize_identifier(normalized_page_type))

    resolved_location = _normalize_location(location)
    resolved_domain = _normalize_domain(own_domain)
    site_base_url = f"https://{resolved_domain}"

    clause_slug = slugify(normalized_clause.replace("_", " "))
    page_type_slug = slugify(normalized_page_type.replace("_", " "))
    slug = f"{DEFAULT_PILLAR_SLUG}{clause_slug}/{page_type_slug}/"
    canonical_url = f"{site_base_url}{slug}"

    clause_phrase = normalized_clause.replace("_", " ")
    page_type_phrase = normalized_page_type.replace("_", " ")
    location_token = "uk" if resolved_location.lower() in {"united kingdom", "uk", "gb"} else resolved_location.lower()
    target_keyword = f"{clause_phrase} {page_type_phrase} {location_token}".strip()

    secondary_keywords = [
        f"{signal} {page_type_phrase} {location_token}".strip()
        for signal in clause_signals
    ]

    title = f"{clause_label} {page_type_label} ({resolved_location}) | {DEFAULT_PRESET_NAME}"
    h1 = f"{clause_label}: {page_type_label} for {resolved_location}"
    meta_description = (
        f"Structured {resolved_location} guide to {clause_label.lower()} ({page_type_label.lower()}): "
        f"{clause_description}"
    )

    recommended_schema_types = list(
        _PAGE_TYPE_SCHEMAS.get(normalized_page_type, ["Article", "WebPage", "BreadcrumbList"])
    )
    waterfall_content_type = _PAGE_TYPE_WATERFALL_ARCHETYPE.get(
        normalized_page_type, "main_service_page"
    )
    target_word_count = _PAGE_TYPE_WORD_COUNT.get(normalized_page_type, 1400)

    required_sections = [
        f"What {clause_label} Covers in {resolved_location}",
        f"Key {page_type_label} Signals ({', '.join(clause_signals[:4])})",
        f"Commercial & Contractual Checkpoints for {clause_label}",
        f"Actionable {page_type_label} Checklist & Next Steps",
        f"Frequently Asked Questions on {clause_label}",
    ]

    internal_links = _build_internal_links(
        clause_family=normalized_clause,
        clause_slug=clause_slug,
        clause_label=clause_label,
        page_type=normalized_page_type,
        slug=slug,
    )

    waterfall_payload_template: Dict[str, Any] = {
        "endpoint": "/v2/generate-masterpiece",
        "method": "POST",
        "payload": {
            "job_id": f"local-cc-{clause_slug}-{page_type_slug}",
            "content_type": waterfall_content_type,
            "keyword": target_keyword,
            "location": resolved_location,
            "topic": h1,
            "desired_outcome": (
                f"Deliver an authoritative {resolved_location} {page_type_label.lower()} blueprint "
                f"for {clause_label.lower()} covering {', '.join(clause_signals)}."
            ),
            "site_description": (
                f"{DEFAULT_PRESET_NAME} ({resolved_domain}) provides commercial contract advisory, "
                f"cost intelligence, and clause-level governance for {resolved_location}."
            ),
            "site_base_url": site_base_url,
            "dry_run": True,
            "defer_media": True,
            "save_local": True,
            "upload_gcs": False,
            "use_adaptive_routing": False,
            "use_council_deliberation": False,
            "include_pipeline_result": True,
            "initial_inputs": {
                "preset": DEFAULT_PRESET_ID,
                "clause_family": normalized_clause,
                "page_type": normalized_page_type,
                "clause_signals": clause_signals,
                "target_slug": slug,
                "canonical_url": canonical_url,
                "recommended_schema_types": recommended_schema_types,
                "site_url": site_base_url,
                "country": DEFAULT_COUNTRY,
            },
        },
    }

    return {
        "status": "ok",
        "mode": "local",
        "preset_id": DEFAULT_PRESET_ID,
        "clause_family": normalized_clause,
        "clause_family_label": clause_label,
        "clause_description": clause_description,
        "page_type": normalized_page_type,
        "page_type_label": page_type_label,
        "location": resolved_location,
        "own_domain": resolved_domain,
        "slug": slug,
        "canonical_url": canonical_url,
        "title": title,
        "h1": h1,
        "meta_description": meta_description,
        "target_keyword": target_keyword,
        "secondary_keywords": secondary_keywords,
        "clause_signals": clause_signals,
        "recommended_schema_types": recommended_schema_types,
        "required_sections": required_sections,
        "target_word_count": target_word_count,
        "internal_links": internal_links,
        "waterfall_payload_template": waterfall_payload_template,
    }


@router.get("/costs-contracts", summary="Preloaded Costs & Contracts SEO research metadata")
async def get_preloaded_costs_contracts() -> Dict[str, Any]:
    """Return structured local Costs & Contracts clause families, page types, preset metadata, and matrix count."""
    return build_costs_contracts_preload(_FULL_SCALE_SUMMARY_PATH)


@router.post("/costs-contracts/blueprint", summary="Generate deterministic local Costs & Contracts page blueprint")
async def create_costs_contracts_blueprint(
    request: CostsContractsBlueprintRequest,
) -> Dict[str, Any]:
    """Validate clause_family and page_type strictly and return a deterministic SEO/GEO page brief."""
    return build_costs_contracts_blueprint(
        clause_family=request.clause_family,
        page_type=request.page_type,
        location=request.location,
        own_domain=request.own_domain,
    )
