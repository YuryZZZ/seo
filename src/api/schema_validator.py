"""
Schema.org Structured Data & GEO Knowledge Graph Validation Engine (TASK-083).

Validates single entity and multi-node @graph JSON-LD structures, verifies Google Rich Result
compliance, detects dangling @id entity references, calculates GEO Entity Confidence Scores,
and performs automated schema remediation and E-E-A-T entity enrichment.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from src.api.schemas import (
    BreadcrumbItemInput,
    SchemaEnrichmentRequest,
    SchemaEnrichmentResponse,
    SchemaEntityValidationSummary,
    SchemaIssue,
    SchemaIssueSeverity,
    SchemaValidationReport,
    SchemaValidationRequest,
)

ISO_DATE_REGEX = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)

SCHEMA_CATALOG: Dict[str, Dict[str, List[str]]] = {
    "Article": {
        "required": ["headline", "author", "datePublished", "publisher"],
        "recommended": ["dateModified", "image", "description", "mainEntityOfPage"],
    },
    "TechArticle": {
        "required": ["headline", "author", "datePublished", "publisher"],
        "recommended": ["dateModified", "image", "description", "dependencies", "proficiencyLevel"],
    },
    "NewsArticle": {
        "required": ["headline", "author", "datePublished", "publisher"],
        "recommended": ["dateModified", "image", "description", "dateline"],
    },
    "BlogPosting": {
        "required": ["headline", "author", "datePublished", "publisher"],
        "recommended": ["dateModified", "image", "description", "mainEntityOfPage"],
    },
    "FAQPage": {
        "required": ["mainEntity"],
        "recommended": ["description"],
    },
    "HowTo": {
        "required": ["name", "step"],
        "recommended": ["description", "image", "totalTime", "supply"],
    },
    "Product": {
        "required": ["name"],
        "recommended": ["image", "description", "offers", "aggregateRating", "review", "brand"],
    },
    "Review": {
        "required": ["itemReviewed", "author", "reviewRating"],
        "recommended": ["reviewBody", "datePublished"],
    },
    "BreadcrumbList": {
        "required": ["itemListElement"],
        "recommended": [],
    },
    "Organization": {
        "required": ["name"],
        "recommended": ["url", "logo", "sameAs", "contactPoint", "knowsAbout"],
    },
    "Person": {
        "required": ["name"],
        "recommended": ["url", "sameAs", "jobTitle", "worksFor", "knowsAbout"],
    },
    "VideoObject": {
        "required": ["name", "thumbnailUrl", "uploadDate"],
        "recommended": ["description", "contentUrl", "duration"],
    },
    "LocalBusiness": {
        "required": ["name", "address"],
        "recommended": ["telephone", "openingHoursSpecification", "geo", "url"],
    },
    "WebPage": {
        "required": ["name"],
        "recommended": ["url", "description", "isPartOf", "breadcrumb"],
    },
}


class SchemaValidatorEngine:
    """Enterprise Schema.org and Knowledge Graph validation engine."""

    @classmethod
    def parse_schema_input(cls, schema_input: Union[Dict[str, Any], str]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Parse raw schema input (dict or JSON string). Returns (data, error_message)."""
        if isinstance(schema_input, dict):
            return schema_input, None
        if isinstance(schema_input, str):
            try:
                parsed = json.loads(schema_input)
                if not isinstance(parsed, dict):
                    return None, "JSON-LD input must be a JSON object"
                return parsed, None
            except json.JSONDecodeError as exc:
                return None, f"Invalid JSON syntax: {str(exc)}"
        return None, "Schema input must be a dictionary or a valid JSON string"

    @staticmethod
    def extract_entities(data: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        """
        Extract all entity nodes from schema.
        Handles both top-level entity and multi-entity '@graph' structures.
        Returns list of (path, entity_dict).
        """
        entities: List[Tuple[str, Dict[str, Any]]] = []
        if "@graph" in data and isinstance(data["@graph"], list):
            for idx, node in enumerate(data["@graph"]):
                if isinstance(node, dict):
                    entities.append((f"@graph[{idx}]", node))
        else:
            entities.append(("root", data))
        return entities

    @classmethod
    def validate_date(cls, date_str: Any, path: str, field_name: str) -> List[SchemaIssue]:
        """Validate that a date string adheres to ISO 8601 format."""
        issues = []
        if not isinstance(date_str, str):
            issues.append(
                SchemaIssue(
                    path=path,
                    field_name=field_name,
                    severity=SchemaIssueSeverity.ERROR,
                    message=f"Field '{field_name}' must be an ISO 8601 date string, got {type(date_str).__name__}.",
                )
            )
        elif not ISO_DATE_REGEX.match(date_str):
            issues.append(
                SchemaIssue(
                    path=path,
                    field_name=field_name,
                    severity=SchemaIssueSeverity.ERROR,
                    message=f"Field '{field_name}' value '{date_str}' is not valid ISO 8601 (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ).",
                )
            )
        return issues

    @classmethod
    def validate_entity(
        cls,
        path: str,
        entity: Dict[str, Any],
        defined_ids: Set[str],
    ) -> Tuple[SchemaEntityValidationSummary, List[SchemaIssue]]:
        """Validate a single Schema.org entity node against rules and rich result standards."""
        issues: List[SchemaIssue] = []
        raw_type = entity.get("@type", "Unknown")
        type_name = raw_type if isinstance(raw_type, str) else "Unknown"

        if "@type" not in entity:
            issues.append(
                SchemaIssue(
                    path=path,
                    field_name="@type",
                    severity=SchemaIssueSeverity.ERROR,
                    message="Missing required property '@type'.",
                )
            )

        spec = SCHEMA_CATALOG.get(type_name)
        required_fields = spec["required"] if spec else []
        recommended_fields = spec["recommended"] if spec else []

        missing_required = []
        missing_recommended = []

        # Check required fields
        for req in required_fields:
            if req not in entity or entity[req] is None or entity[req] == "":
                missing_required.append(req)
                issues.append(
                    SchemaIssue(
                        path=f"{path}.{req}",
                        field_name=req,
                        severity=SchemaIssueSeverity.ERROR,
                        message=f"Entity '{type_name}' is missing required Google Rich Result field '{req}'.",
                    )
                )

        # Check recommended fields
        for rec in recommended_fields:
            if rec not in entity or entity[rec] is None or entity[rec] == "":
                missing_recommended.append(rec)
                issues.append(
                    SchemaIssue(
                        path=f"{path}.{rec}",
                        field_name=rec,
                        severity=SchemaIssueSeverity.WARNING,
                        message=f"Entity '{type_name}' is missing recommended field '{rec}' for enhanced search appearance.",
                    )
                )

        # Date validations
        date_fields = ["datePublished", "dateModified", "uploadDate"]
        for df in date_fields:
            if df in entity and entity[df]:
                issues.extend(cls.validate_date(entity[df], f"{path}.{df}", df))

        # Freshness warning: Article with datePublished but missing dateModified
        if type_name in ["Article", "TechArticle", "NewsArticle", "BlogPosting"]:
            if "datePublished" in entity and "dateModified" not in entity:
                issues.append(
                    SchemaIssue(
                        path=f"{path}.dateModified",
                        field_name="dateModified",
                        severity=SchemaIssueSeverity.WARNING,
                        message="Missing 'dateModified'. Search engines and GEO LLMs prioritize content with explicit last-modified timestamps.",
                    )
                )

        # FAQPage validation
        if type_name == "FAQPage" and "mainEntity" in entity:
            main_entity = entity["mainEntity"]
            if not isinstance(main_entity, list) or len(main_entity) == 0:
                issues.append(
                    SchemaIssue(
                        path=f"{path}.mainEntity",
                        field_name="mainEntity",
                        severity=SchemaIssueSeverity.ERROR,
                        message="FAQPage 'mainEntity' must be a non-empty list of Question objects.",
                    )
                )
            else:
                for q_idx, q in enumerate(main_entity):
                    if isinstance(q, dict):
                        if "name" not in q:
                            issues.append(
                                SchemaIssue(
                                    path=f"{path}.mainEntity[{q_idx}].name",
                                    field_name="name",
                                    severity=SchemaIssueSeverity.ERROR,
                                    message=f"Question #{q_idx+1} in FAQPage is missing 'name'.",
                                )
                            )
                        if "acceptedAnswer" not in q or not isinstance(q.get("acceptedAnswer"), dict) or "text" not in q["acceptedAnswer"]:
                            issues.append(
                                SchemaIssue(
                                    path=f"{path}.mainEntity[{q_idx}].acceptedAnswer",
                                    field_name="acceptedAnswer",
                                    severity=SchemaIssueSeverity.ERROR,
                                    message=f"Question #{q_idx+1} is missing a valid 'acceptedAnswer.text'.",
                                )
                            )

        # BreadcrumbList validation
        if type_name == "BreadcrumbList" and "itemListElement" in entity:
            items = entity["itemListElement"]
            if not isinstance(items, list) or len(items) == 0:
                issues.append(
                    SchemaIssue(
                        path=f"{path}.itemListElement",
                        field_name="itemListElement",
                        severity=SchemaIssueSeverity.ERROR,
                        message="BreadcrumbList 'itemListElement' must be a non-empty list.",
                    )
                )

        # Dangling @id checks in properties
        for key, val in entity.items():
            if isinstance(val, dict) and "@id" in val and len(val) == 1:
                ref_id = val["@id"]
                if defined_ids and ref_id not in defined_ids:
                    issues.append(
                        SchemaIssue(
                            path=f"{path}.{key}.@id",
                            field_name=key,
                            severity=SchemaIssueSeverity.WARNING,
                            message=f"Dangling reference: '@id' '{ref_id}' is not defined within the knowledge graph.",
                        )
                    )

        errors_count = sum(1 for i in issues if i.severity == SchemaIssueSeverity.ERROR)
        warnings_count = sum(1 for i in issues if i.severity == SchemaIssueSeverity.WARNING)

        summary = SchemaEntityValidationSummary(
            type_name=type_name,
            is_valid=(errors_count == 0),
            errors_count=errors_count,
            warnings_count=warnings_count,
            missing_required_fields=missing_required,
            missing_recommended_fields=missing_recommended,
        )

        return summary, issues

    @classmethod
    def compute_geo_score(
        cls,
        entities: List[Dict[str, Any]],
        issues: List[SchemaIssue],
    ) -> float:
        """
        Compute GEO Entity Confidence Score (0.0 to 100.0).
        - Syntax & Required Validations (40 pts)
        - E-E-A-T Entity Linkage & sameAs signals (35 pts)
        - Freshness & Canonical Signals (25 pts)
        """
        # 1. Syntax & Required (40 pts)
        syntax_score = 40.0
        error_count = sum(1 for i in issues if i.severity == SchemaIssueSeverity.ERROR)
        syntax_score = max(0.0, syntax_score - (error_count * 10.0))

        # 2. E-E-A-T Linkage (35 pts)
        eeat_score = 0.0
        types_present = {e.get("@type") for e in entities if isinstance(e, dict)}

        # Author checks
        has_author_same_as = False
        has_publisher_logo = False
        for e in entities:
            t = e.get("@type")
            if t == "Person":
                if e.get("sameAs") and len(e["sameAs"]) > 0:
                    has_author_same_as = True
                if e.get("knowsAbout") or e.get("jobTitle"):
                    eeat_score += 5.0
            elif t == "Organization":
                if e.get("logo"):
                    has_publisher_logo = True
                if e.get("sameAs") and len(e["sameAs"]) > 0:
                    eeat_score += 5.0

            # Nested author / publisher
            if "author" in e and isinstance(e["author"], dict):
                if e["author"].get("sameAs"):
                    has_author_same_as = True
            if "publisher" in e and isinstance(e["publisher"], dict):
                if e["publisher"].get("logo"):
                    has_publisher_logo = True

        if has_author_same_as:
            eeat_score += 15.0
        if has_publisher_logo:
            eeat_score += 10.0

        if "BreadcrumbList" in types_present:
            eeat_score += 5.0

        eeat_score = min(35.0, eeat_score)

        # 3. Freshness & Canonical (25 pts)
        freshness_score = 0.0
        has_date_published = any(bool(e.get("datePublished")) for e in entities)
        has_date_modified = any(bool(e.get("dateModified")) for e in entities)
        has_canonical = any(bool(e.get("url") or e.get("mainEntityOfPage")) for e in entities)

        if has_date_published:
            freshness_score += 10.0
        if has_date_modified:
            freshness_score += 10.0
        if has_canonical:
            freshness_score += 5.0

        freshness_score = min(25.0, freshness_score)

        total_score = syntax_score + eeat_score + freshness_score
        return round(min(100.0, max(0.0, total_score)), 1)

    @classmethod
    def remediate_schema(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """Automatically fix common schema issues."""
        remediated = copy.deepcopy(data)

        # Ensure @context
        if "@context" not in remediated or not remediated["@context"]:
            remediated["@context"] = "https://schema.org"

        def _clean_node(node: Dict[str, Any]):
            # Auto-inject dateModified if datePublished exists but dateModified missing
            if "datePublished" in node and "dateModified" not in node:
                node["dateModified"] = node["datePublished"]

            # Normalize simple dates
            for df in ["datePublished", "dateModified", "uploadDate"]:
                if df in node and isinstance(node[df], str):
                    val = node[df].strip()
                    # If date only (YYYY-MM-DD), make it valid ISO datetime
                    if re.match(r"^\d{4}-\d{2}-\d{2}$", val):
                        node[df] = f"{val}T00:00:00Z"

        if "@graph" in remediated and isinstance(remediated["@graph"], list):
            for node in remediated["@graph"]:
                if isinstance(node, dict):
                    _clean_node(node)
        else:
            _clean_node(remediated)

        return remediated

    @classmethod
    def validate(cls, request: SchemaValidationRequest) -> SchemaValidationReport:
        """Execute complete schema validation pipeline."""
        data, err = cls.parse_schema_input(request.schema_data)
        if err:
            return SchemaValidationReport(
                is_valid=False,
                total_entities=0,
                geo_entity_score=0.0,
                issues=[
                    SchemaIssue(
                        path="root",
                        field_name=None,
                        severity=SchemaIssueSeverity.ERROR,
                        message=err,
                    )
                ],
                entity_summaries=[],
                remediated_schema=None,
                validated_at=datetime.now(timezone.utc),
            )

        entities_with_paths = cls.extract_entities(data)
        defined_ids: Set[str] = set()
        for _, ent in entities_with_paths:
            if "@id" in ent and isinstance(ent["@id"], str):
                defined_ids.add(ent["@id"])

        all_issues: List[SchemaIssue] = []
        summaries: List[SchemaEntityValidationSummary] = []

        # Context check
        if "@context" not in data or "schema.org" not in str(data.get("@context", "")).lower():
            all_issues.append(
                SchemaIssue(
                    path="root.@context",
                    field_name="@context",
                    severity=SchemaIssueSeverity.WARNING,
                    message="Missing or non-standard '@context'. Recommended: 'https://schema.org'.",
                )
            )

        raw_entities = []
        for path, ent in entities_with_paths:
            raw_entities.append(ent)
            summary, ent_issues = cls.validate_entity(path, ent, defined_ids)
            summaries.append(summary)
            all_issues.extend(ent_issues)

        # Target URL match check if provided
        if request.target_url:
            matched_url = False
            for ent in raw_entities:
                if ent.get("url") == request.target_url or ent.get("mainEntityOfPage") == request.target_url:
                    matched_url = True
                    break
            if not matched_url:
                all_issues.append(
                    SchemaIssue(
                        path="root.url",
                        field_name="url",
                        severity=SchemaIssueSeverity.INFO,
                        message=f"Target URL '{request.target_url}' not explicitly referenced in schema entity url/mainEntityOfPage.",
                    )
                )

        geo_score = cls.compute_geo_score(raw_entities, all_issues)
        has_errors = any(i.severity == SchemaIssueSeverity.ERROR for i in all_issues)

        remediated = None
        if request.auto_remediate:
            remediated = cls.remediate_schema(data)

        return SchemaValidationReport(
            is_valid=not has_errors,
            total_entities=len(raw_entities),
            geo_entity_score=geo_score,
            issues=all_issues,
            entity_summaries=summaries,
            remediated_schema=remediated,
            validated_at=datetime.now(timezone.utc),
        )

    @classmethod
    def enrich_schema(cls, request: SchemaEnrichmentRequest) -> SchemaEnrichmentResponse:
        """
        Enrich base schema with authoritative E-E-A-T entity graph nodes:
        - Author Person with sameAs social profiles
        - Publisher Organization with logo and sameAs
        - BreadcrumbList
        """
        # Validate base score first
        base_report = cls.validate(SchemaValidationRequest(schema_data=request.base_schema))
        geo_before = base_report.geo_entity_score

        enriched = copy.deepcopy(request.base_schema)
        enriched["@context"] = "https://schema.org"

        entities_added: List[str] = []

        # Convert to @graph if not already
        if "@graph" not in enriched:
            root_node = {k: v for k, v in enriched.items() if k != "@context"}
            enriched = {
                "@context": "https://schema.org",
                "@graph": [root_node],
            }

        graph: List[Dict[str, Any]] = enriched["@graph"]

        # 1. Author Person Node
        author_id = "https://example.com/#author"
        if request.author_name:
            author_node = {
                "@type": "Person",
                "@id": author_id,
                "name": request.author_name,
                "sameAs": request.author_same_as or [],
                "jobTitle": "Lead Subject Matter Expert",
            }
            graph.append(author_node)
            entities_added.append(f"Person ({request.author_name})")

            # Link author in primary article if present
            for node in graph:
                if node.get("@type") in ["Article", "TechArticle", "NewsArticle", "BlogPosting"]:
                    node["author"] = {"@id": author_id}

        # 2. Publisher Organization Node
        publisher_id = "https://example.com/#organization"
        if request.publisher_name:
            pub_node = {
                "@type": "Organization",
                "@id": publisher_id,
                "name": request.publisher_name,
                "logo": {
                    "@type": "ImageObject",
                    "url": request.publisher_logo_url or "https://example.com/logo.png",
                },
                "sameAs": request.publisher_same_as or [],
            }
            graph.append(pub_node)
            entities_added.append(f"Organization ({request.publisher_name})")

            # Link publisher in primary article
            for node in graph:
                if node.get("@type") in ["Article", "TechArticle", "NewsArticle", "BlogPosting"]:
                    node["publisher"] = {"@id": publisher_id}

        # 3. Canonical URL injection
        if request.canonical_url:
            for node in graph:
                if node.get("@type") in ["Article", "TechArticle", "NewsArticle", "BlogPosting", "WebPage"]:
                    node["url"] = request.canonical_url
                    node["mainEntityOfPage"] = request.canonical_url

        # 4. BreadcrumbList Node
        if request.breadcrumbs and len(request.breadcrumbs) > 0:
            crumb_elements = []
            for idx, b in enumerate(request.breadcrumbs, start=1):
                crumb_elements.append({
                    "@type": "ListItem",
                    "position": idx,
                    "name": b.name,
                    "item": b.url,
                })
            crumb_node = {
                "@type": "BreadcrumbList",
                "@id": f"{request.canonical_url or 'https://example.com'}#breadcrumbs",
                "itemListElement": crumb_elements,
            }
            graph.append(crumb_node)
            entities_added.append("BreadcrumbList")

        # Re-validate enriched schema to get new score
        after_report = cls.validate(SchemaValidationRequest(schema_data=enriched))
        geo_after = after_report.geo_entity_score

        return SchemaEnrichmentResponse(
            enriched_schema=enriched,
            entities_added=entities_added,
            geo_score_before=geo_before,
            geo_score_after=geo_after,
            enriched_at=datetime.now(timezone.utc),
        )
