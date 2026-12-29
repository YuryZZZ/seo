"""
Enterprise Multi-Modal Visual Search, Google Lens & Image Entity Optimization Platform (TASK-119).

Provides deep auditing, enrichment, and optimization of visual assets for:
- Google Lens multi-modal visual entity extraction (objects, products, styles, landmarks)
- Google Lens Multi-Search query synthesis (image + text refinement combinations)
- Google Discover visual eligibility (min 1200px width, max-image-preview:large, aspect ratios)
- Google Images Licensable Badge compliance (IPTC Web Statement of Rights & AcquireLicensePage)
- Semantic co-occurrence alignment across filenames, alt text, captions, and surrounding copy
- Schema.org ImageObject JSON-LD structured data generation
- Authoritative Google visual search standards and guidelines catalog
"""

import json
import logging
import math
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    ContextAlignmentRequest,
    ContextAlignmentResponse,
    ImageSchemaGenRequest,
    ImageSchemaGenResponse,
    MultiSearchQuery,
    MultiSearchVariationsRequest,
    MultiSearchVariationsResponse,
    VisualEntity,
    VisualEntityCategory,
    VisualReadinessScore,
    VisualReadinessTier,
    VisualSearchAuditRequest,
    VisualSearchAuditResponse,
    VisualSearchStandardsResponse,
)

logger = logging.getLogger(__name__)


class EnterpriseVisualSearchEngine:
    """
    Enterprise-grade engine for Multi-Modal Visual Search, Google Lens,
    Discover Image Eligibility, and Visual Entity Disambiguation.
    """

    # Stopwords to exclude during semantic co-occurrence tokenization
    STOPWORDS: Set[str] = {
        "a", "an", "the", "in", "on", "at", "to", "for", "of", "with", "by",
        "and", "or", "is", "are", "was", "were", "this", "that", "these", "those",
        "it", "its", "from", "as", "be", "have", "has", "had", "image", "photo",
        "picture", "pic", "graphic", "screenshot", "file", "asset"
    }

    # Curated knowledge graph entity catalog (Wikidata QID + Schema.org mappings)
    KNOWN_ENTITIES: List[Dict[str, Any]] = [
        {"name": "Nike", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q483881", "schema_type": "Brand"},
        {"name": "Apple", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q312", "schema_type": "Brand"},
        {"name": "Sony", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q41187", "schema_type": "Brand"},
        {"name": "Samsung", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q20718", "schema_type": "Brand"},
        {"name": "Herman Miller", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q1610292", "schema_type": "Brand"},
        {"name": "IKEA", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q54078", "schema_type": "Brand"},
        {"name": "Rolex", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q62288", "schema_type": "Brand"},
        {"name": "Patagonia", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q1670830", "schema_type": "Brand"},
        {"name": "Dyson", "category": VisualEntityCategory.BRAND, "wikidata_id": "Q1269228", "schema_type": "Brand"},
        {"name": "Ergonomic Chair", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q15026", "schema_type": "Product"},
        {"name": "Office Chair", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q15026", "schema_type": "Product"},
        {"name": "Laptop", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q3962", "schema_type": "Product"},
        {"name": "Running Shoes", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q159954", "schema_type": "Product"},
        {"name": "Sneakers", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q159954", "schema_type": "Product"},
        {"name": "Mechanical Keyboard", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q1143899", "schema_type": "Product"},
        {"name": "Smartwatch", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q519890", "schema_type": "Product"},
        {"name": "Wireless Headphones", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q64412", "schema_type": "Product"},
        {"name": "Standing Desk", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q7602517", "schema_type": "Product"},
        {"name": "Blazer", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q883195", "schema_type": "Product"},
        {"name": "Coffee Maker", "category": VisualEntityCategory.PRODUCT, "wikidata_id": "Q622521", "schema_type": "Product"},
        {"name": "Eiffel Tower", "category": VisualEntityCategory.LANDMARK, "wikidata_id": "Q243", "schema_type": "Place"},
        {"name": "Statue of Liberty", "category": VisualEntityCategory.LANDMARK, "wikidata_id": "Q9202", "schema_type": "Place"},
        {"name": "Colosseum", "category": VisualEntityCategory.LANDMARK, "wikidata_id": "Q10285", "schema_type": "Place"},
        {"name": "Golden Gate Bridge", "category": VisualEntityCategory.LANDMARK, "wikidata_id": "Q44440", "schema_type": "Place"},
        {"name": "Big Ben", "category": VisualEntityCategory.LANDMARK, "wikidata_id": "Q41225", "schema_type": "Place"},
        {"name": "Leather", "category": VisualEntityCategory.MATERIAL, "wikidata_id": "Q286", "schema_type": "Thing"},
        {"name": "Mesh", "category": VisualEntityCategory.MATERIAL, "wikidata_id": "Q189728", "schema_type": "Thing"},
        {"name": "Wood", "category": VisualEntityCategory.MATERIAL, "wikidata_id": "Q287", "schema_type": "Thing"},
        {"name": "Linen", "category": VisualEntityCategory.MATERIAL, "wikidata_id": "Q142632", "schema_type": "Thing"},
        {"name": "Aluminum", "category": VisualEntityCategory.MATERIAL, "wikidata_id": "Q663", "schema_type": "Thing"},
        {"name": "Minimalist", "category": VisualEntityCategory.STYLE, "wikidata_id": "Q173436", "schema_type": "Thing"},
        {"name": "Modern", "category": VisualEntityCategory.STYLE, "wikidata_id": "Q25390", "schema_type": "Thing"},
        {"name": "Vintage", "category": VisualEntityCategory.STYLE, "wikidata_id": "Q1118128", "schema_type": "Thing"},
        {"name": "Industrial", "category": VisualEntityCategory.STYLE, "wikidata_id": "Q1661993", "schema_type": "Thing"},
        {"name": "Scandinavian", "category": VisualEntityCategory.STYLE, "wikidata_id": "Q7429699", "schema_type": "Thing"},
        {"name": "Black", "category": VisualEntityCategory.COLOR, "wikidata_id": "Q23445", "schema_type": "Thing"},
        {"name": "White", "category": VisualEntityCategory.COLOR, "wikidata_id": "Q23444", "schema_type": "Thing"},
        {"name": "Blue", "category": VisualEntityCategory.COLOR, "wikidata_id": "Q1088", "schema_type": "Thing"},
        {"name": "Navy", "category": VisualEntityCategory.COLOR, "wikidata_id": "Q428148", "schema_type": "Thing"},
        {"name": "Beige", "category": VisualEntityCategory.COLOR, "wikidata_id": "Q843607", "schema_type": "Thing"},
        {"name": "Olive", "category": VisualEntityCategory.COLOR, "wikidata_id": "Q1258660", "schema_type": "Thing"},
        {"name": "Grey", "category": VisualEntityCategory.COLOR, "wikidata_id": "Q42519", "schema_type": "Thing"},
    ]

    # Unsafe keywords triggering SafeSearch violations
    SAFESEARCH_VIOLATION_TERMS: Set[str] = {
        "nsfw", "porn", "xxx", "nude", "nudity", "gore", "bloody", "weapon",
        "assault", "counterfeit", "fake-pharma", "pirated", "hacked", "explicit"
    }

    # Camera default naming patterns indicative of poor SEO hygiene
    CAMERA_NAME_PATTERNS = [
        re.compile(r"^img[_\-\d]+", re.IGNORECASE),
        re.compile(r"^dsc[_\-\d]+", re.IGNORECASE),
        re.compile(r"^dcim[_\-\d]+", re.IGNORECASE),
        re.compile(r"^screenshot[_\-\d]+", re.IGNORECASE),
        re.compile(r"^screen[_\s\-]?shot", re.IGNORECASE),
        re.compile(r"^unnamed[_\-\d]*", re.IGNORECASE),
        re.compile(r"^image[_\-\d]+", re.IGNORECASE),
        re.compile(r"^[0-9a-f]{16,64}$", re.IGNORECASE),  # Raw hashes
    ]

    def __init__(self) -> None:
        """Initialize the Enterprise Visual Search Engine."""
        logger.info("EnterpriseVisualSearchEngine initialized successfully.")

    # --------------------------------------------------------------------------
    # 1. Resolution, Aspect Ratio & Discover Eligibility
    # --------------------------------------------------------------------------

    def audit_resolution_and_aspect_ratio(
        self,
        width: int,
        height: int,
        has_max_preview_large: bool = True,
    ) -> Dict[str, Any]:
        """
        Audit image dimensions against Google Discover and Google Lens criteria.

        Google Discover requires:
        - Width >= 1200px
        - max-image-preview:large robots meta tag
        - Aspect ratios of 16:9, 4:3, or 1:1

        Google Lens optimal clarity:
        - Width and height >= 800px
        - Clear subject definition
        """
        warnings: List[str] = []
        recommendations: List[str] = []

        if width <= 0 or height <= 0:
            return {
                "score": 0.0,
                "aspect_ratio_float": 0.0,
                "aspect_ratio_str": "invalid",
                "discover_eligible": False,
                "lens_clarity_tier": "CRITICAL",
                "warnings": ["Invalid image dimensions (width or height <= 0)."],
                "recommendations": ["Ensure image has positive pixel dimensions."],
            }

        aspect_ratio_float = round(width / height, 3)

        # Classify aspect ratio
        if 1.70 <= aspect_ratio_float <= 1.85:
            aspect_ratio_str = "16:9"
        elif 1.30 <= aspect_ratio_float <= 1.37:
            aspect_ratio_str = "4:3"
        elif 0.95 <= aspect_ratio_float <= 1.05:
            aspect_ratio_str = "1:1"
        elif 0.70 <= aspect_ratio_float <= 0.80:
            aspect_ratio_str = "3:4"
        elif 0.54 <= aspect_ratio_float <= 0.60:
            aspect_ratio_str = "9:16"
        else:
            aspect_ratio_str = f"{aspect_ratio_float}:1"

        # Check Discover eligibility
        meets_discover_width = width >= 1200
        meets_discover_aspect = aspect_ratio_str in ["16:9", "4:3", "1:1"]
        discover_eligible = meets_discover_width and meets_discover_aspect and has_max_preview_large

        if not meets_discover_width:
            warnings.append(f"Image width ({width}px) is below Google Discover threshold (1200px).")
            recommendations.append("Increase image width to at least 1200px for Google Discover card eligibility.")

        if not meets_discover_aspect:
            warnings.append(f"Aspect ratio ({aspect_ratio_str}) is outside Google Discover standards (16:9, 4:3, 1:1).")
            recommendations.append("Crop or frame lead visual assets to standard 16:9 (1200x675) or 4:3 ratios.")

        if not has_max_preview_large:
            warnings.append("Missing 'max-image-preview:large' robots directive.")
            recommendations.append("Add <meta name='robots' content='max-image-preview:large'> to page header.")

        # Compute resolution factor score (0.0 to 25.0)
        score = 0.0
        if width >= 1200:
            score += 15.0
            lens_clarity_tier = "OPTIMAL"
        elif width >= 800:
            score += 11.0
            lens_clarity_tier = "ACCEPTABLE"
        elif width >= 400:
            score += 6.0
            lens_clarity_tier = "DEGRADED"
        else:
            score += 2.0
            lens_clarity_tier = "CRITICAL"
            warnings.append(f"Image resolution ({width}x{height}) is too low for reliable Google Lens recognition.")
            recommendations.append("Provide high-resolution imagery (>= 800px) to enable precise visual feature extraction.")

        # Aspect ratio scoring
        if aspect_ratio_str in ["16:9", "4:3", "1:1"]:
            score += 7.0
        elif 0.5 <= aspect_ratio_float <= 2.2:
            score += 4.0
        else:
            score += 1.0
            warnings.append(f"Extreme aspect ratio ({aspect_ratio_str}) risks severe cropping in visual carousels.")
            recommendations.append("Avoid extreme panoramic or ultra-tall banner aspect ratios for primary images.")

        if has_max_preview_large:
            score += 3.0

        score = min(25.0, round(score, 1))

        return {
            "score": score,
            "aspect_ratio_float": aspect_ratio_float,
            "aspect_ratio_str": aspect_ratio_str,
            "discover_eligible": discover_eligible,
            "lens_clarity_tier": lens_clarity_tier,
            "warnings": warnings,
            "recommendations": recommendations,
        }

    # --------------------------------------------------------------------------
    # 2. Semantic Co-occurrence & Context Alignment
    # --------------------------------------------------------------------------

    def _tokenize_text(self, text: str) -> List[str]:
        """Normalize and tokenize text into clean content tokens."""
        if not text:
            return []
        cleaned = re.sub(r"[^a-zA-Z0-9\s\-_]", " ", text.lower())
        raw_tokens = re.split(r"[\s\-_]+", cleaned)
        return [t for t in raw_tokens if t and len(t) > 1 and t not in self.STOPWORDS]

    def audit_semantic_co_occurrence(
        self,
        filename: str,
        alt_text: str,
        caption: str,
        target_keyword: str,
        heading: str,
        surrounding_text: str,
    ) -> Dict[str, Any]:
        """
        Audit multi-signal semantic co-occurrence between image tags and document text.
        """
        warnings: List[str] = []
        recommendations: List[str] = []

        kw_tokens = set(self._tokenize_text(target_keyword))
        heading_tokens = set(self._tokenize_text(heading))
        surrounding_tokens = set(self._tokenize_text(surrounding_text))
        combined_doc_tokens = kw_tokens.union(heading_tokens).union(surrounding_tokens)

        # 1. Filename Analysis
        parsed_name = os.path.splitext(os.path.basename(filename))[0]
        is_camera_default = any(pat.search(parsed_name) for pat in self.CAMERA_NAME_PATTERNS)
        fn_tokens = set(self._tokenize_text(parsed_name))

        if not parsed_name or is_camera_default:
            filename_score = 15.0
            warnings.append(f"Image filename '{filename}' appears to be a camera default or non-descriptive name.")
            recommendations.append(f"Rename image using descriptive kebab-case tokens related to '{target_keyword}'.")
        else:
            overlap = fn_tokens.intersection(combined_doc_tokens)
            if overlap:
                filename_score = min(100.0, 50.0 + len(overlap) * 20.0)
            else:
                filename_score = 65.0

        # 2. Alt Text Analysis
        alt_clean = alt_text.strip()
        alt_tokens = set(self._tokenize_text(alt_clean))
        alt_len = len(alt_clean)

        if not alt_clean:
            alt_text_score = 0.0
            warnings.append("Alt text attribute is completely missing or empty.")
            recommendations.append("Provide a descriptive, accessible alt text (50-125 characters).")
        elif alt_clean.lower().startswith("image of") or alt_clean.lower().startswith("picture of"):
            alt_text_score = 50.0
            warnings.append("Alt text contains redundant filler prefix ('image of' / 'picture of').")
            recommendations.append("Remove 'image of' prefix and describe the focal entity directly.")
        elif alt_len < 20:
            alt_text_score = 60.0
            warnings.append("Alt text is brief and may lack sufficient context for visual screen readers and Lens.")
            recommendations.append("Expand alt text to 50-125 characters with contextual entity attributes.")
        elif alt_len > 150:
            alt_text_score = 70.0
            warnings.append("Alt text is unusually long (>150 chars), risking keyword stuffing.")
            recommendations.append("Condense alt text to concise entity description under 125 characters.")
        else:
            alt_overlap = alt_tokens.intersection(combined_doc_tokens)
            if alt_overlap:
                alt_text_score = min(100.0, 70.0 + len(alt_overlap) * 10.0)
            else:
                alt_text_score = 75.0

        # 3. Caption Analysis
        cap_clean = caption.strip() if caption else ""
        cap_tokens = set(self._tokenize_text(cap_clean))
        if not cap_clean:
            caption_score = 40.0
            recommendations.append("Add a visible <figcaption> or caption to anchor the image to surrounding copy.")
        else:
            cap_overlap = cap_tokens.intersection(combined_doc_tokens)
            caption_score = min(100.0, 60.0 + len(cap_overlap) * 15.0)

        # 4. Surrounding Text Proximity
        if not surrounding_text.strip():
            surrounding_score = 45.0
            recommendations.append("Ensure image is enclosed within relevant editorial body copy.")
        else:
            doc_overlap = alt_tokens.union(fn_tokens).intersection(surrounding_tokens)
            surrounding_score = min(100.0, 60.0 + len(doc_overlap) * 10.0)

        # Composite Co-occurrence Score (0.0 to 100.0)
        co_occurrence_score = round(
            (filename_score * 0.25)
            + (alt_text_score * 0.35)
            + (caption_score * 0.20)
            + (surrounding_score * 0.20),
            1
        )

        # Weighted co_occurrence_factor (max 25.0)
        co_occurrence_factor = round((co_occurrence_score / 100.0) * 25.0, 1)

        return {
            "co_occurrence_score": co_occurrence_score,
            "co_occurrence_factor": co_occurrence_factor,
            "filename_score": round(filename_score, 1),
            "alt_text_score": round(alt_text_score, 1),
            "caption_score": round(caption_score, 1),
            "surrounding_text_score": round(surrounding_score, 1),
            "warnings": warnings,
            "recommendations": recommendations,
        }

    # --------------------------------------------------------------------------
    # 3. Visual Entity & Knowledge Graph Detection
    # --------------------------------------------------------------------------

    def detect_visual_entities(
        self,
        text_context: str,
        target_keyword: str = "",
    ) -> List[VisualEntity]:
        """
        Detect visual entities, brands, products, materials, and landmarks from context.
        """
        detected: List[VisualEntity] = []
        combined_text = f"{text_context} {target_keyword}".lower()
        seen_names: Set[str] = set()

        for item in self.KNOWN_ENTITIES:
            name = item["name"]
            if name.lower() in combined_text and name not in seen_names:
                # Compute confidence based on exact matches and occurrences
                matches = len(re.findall(r"\b" + re.escape(name.lower()) + r"\b", combined_text))
                confidence = min(0.98, 0.70 + (matches * 0.08))

                detected.append(
                    VisualEntity(
                        name=name,
                        category=item["category"],
                        confidence=round(confidence, 2),
                        wikidata_id=item["wikidata_id"],
                        schema_type=item["schema_type"],
                    )
                )
                seen_names.add(name)

        # Fallback if no curated entities found but target keyword exists
        if not detected and target_keyword:
            detected.append(
                VisualEntity(
                    name=target_keyword.title(),
                    category=VisualEntityCategory.OBJECT,
                    confidence=0.65,
                    wikidata_id=None,
                    schema_type="Thing",
                )
            )

        return detected

    # --------------------------------------------------------------------------
    # 4. Google Lens Multi-Search Formulation
    # --------------------------------------------------------------------------

    def generate_multi_search_variations(
        self,
        primary_entity: str,
        attributes: Optional[Dict[str, str]] = None,
        target_query: Optional[str] = None,
    ) -> List[MultiSearchQuery]:
        """
        Generate Google Lens Multi-Search queries (visual image + text refinement).
        """
        queries: List[MultiSearchQuery] = []
        base_entity = target_query or primary_entity

        # Standard attribute refinement matrices
        color_variants = ["in black", "in neutral beige", "in dark navy", "in forest green"]
        material_variants = ["in genuine leather", "in breathable mesh", "in solid wood", "in premium linen"]
        style_variants = ["modern minimalist style", "vintage retro design", "ergonomic edition", "scandinavian aesthetic"]
        occasion_variants = ["for small spaces", "for modern home office", "for professional studio", "travel size"]
        intent_variants = ["affordable alternative", "dupe under $100", "luxury version", "styling ideas"]

        # If user passed custom attributes, prepend targeted queries
        if attributes:
            for attr_key, attr_val in attributes.items():
                queries.append(
                    MultiSearchQuery(
                        query_text=f"{base_entity} in {attr_val}",
                        attribute_type=attr_key,
                        intent="specification_lookup",
                        estimated_lens_propensity=92.0,
                    )
                )

        # Add color variations
        for c in color_variants[:2]:
            queries.append(
                MultiSearchQuery(
                    query_text=f"{base_entity} {c}",
                    attribute_type="color",
                    intent="color_alternative",
                    estimated_lens_propensity=88.0,
                )
            )

        # Add material variations
        for m in material_variants[:2]:
            queries.append(
                MultiSearchQuery(
                    query_text=f"{base_entity} {m}",
                    attribute_type="material",
                    intent="material_alternative",
                    estimated_lens_propensity=84.0,
                )
            )

        # Add style variations
        for s in style_variants[:2]:
            queries.append(
                MultiSearchQuery(
                    query_text=f"{base_entity} {s}",
                    attribute_type="style",
                    intent="aesthetic_refinement",
                    estimated_lens_propensity=81.0,
                )
            )

        # Add occasion variations
        for o in occasion_variants[:2]:
            queries.append(
                MultiSearchQuery(
                    query_text=f"{base_entity} {o}",
                    attribute_type="occasion",
                    intent="usage_context",
                    estimated_lens_propensity=79.0,
                )
            )

        # Add commercial intent variation
        for i in intent_variants[:2]:
            queries.append(
                MultiSearchQuery(
                    query_text=f"{base_entity} {i}",
                    attribute_type="commercial_intent",
                    intent="shopping_comparison",
                    estimated_lens_propensity=85.0,
                )
            )

        return queries

    # --------------------------------------------------------------------------
    # 5. IPTC / EXIF Licensing & SafeSearch Compliance
    # --------------------------------------------------------------------------

    def audit_safesearch_and_licensing(
        self,
        text_context: str,
        license_url: Optional[str] = None,
        creator_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Audit Google SafeSearch compliance and Google Images Licensable Badge eligibility.
        """
        warnings: List[str] = []
        recommendations: List[str] = []

        # 1. SafeSearch Compliance Check
        context_lower = text_context.lower()
        violating_terms = [term for term in self.SAFESEARCH_VIOLATION_TERMS if re.search(r"\b" + re.escape(term) + r"\b", context_lower)]
        safesearch_compliant = len(violating_terms) == 0

        if not safesearch_compliant:
            warnings.append(f"Content context contains terms triggering SafeSearch suppression: {', '.join(violating_terms)}")
            recommendations.append("Ensure visual asset and metadata avoid explicit, racy, or restricted terminology.")
            compliance_factor = 5.0
        else:
            compliance_factor = 15.0

        # 2. Licensing / Licensable Badge Check
        licensable_badge_eligible = bool(license_url and license_url.startswith("http"))

        metadata_factor = 0.0
        if licensable_badge_eligible:
            metadata_factor += 12.0
        else:
            warnings.append("Missing image licensing URL (Web Statement of Rights).")
            recommendations.append("Provide a valid license URL to qualify for the Google Images 'Licensable' badge.")

        if creator_name and len(creator_name.strip()) > 1:
            metadata_factor += 8.0
        else:
            warnings.append("Missing creator or photographer credit metadata.")
            recommendations.append("Attribute creator name or organization in EXIF/IPTC and Schema.org metadata.")

        metadata_factor = min(20.0, round(metadata_factor, 1))

        return {
            "safesearch_compliant": safesearch_compliant,
            "licensable_badge_eligible": licensable_badge_eligible,
            "metadata_factor": metadata_factor,
            "compliance_factor": compliance_factor,
            "warnings": warnings,
            "recommendations": recommendations,
        }

    # --------------------------------------------------------------------------
    # 6. Schema.org ImageObject JSON-LD Generator
    # --------------------------------------------------------------------------

    def generate_image_object_schema(
        self,
        content_url: str,
        name: str,
        thumbnail_url: Optional[str] = None,
        caption: Optional[str] = None,
        description: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        creator_name: Optional[str] = None,
        creator_type: str = "Organization",
        license_url: Optional[str] = None,
        acquire_license_page: Optional[str] = None,
        representative_of_page: bool = True,
        about_entities: Optional[List[str]] = None,
    ) -> ImageSchemaGenResponse:
        """
        Generate complete Schema.org ImageObject JSON-LD markup with licensing badge.
        """
        warnings: List[str] = []

        schema_json: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "ImageObject",
            "contentUrl": content_url,
            "name": name,
        }

        if thumbnail_url:
            schema_json["thumbnailUrl"] = thumbnail_url
        if caption:
            schema_json["caption"] = caption
        if description:
            schema_json["description"] = description
        if width and height:
            schema_json["width"] = f"{width} px"
            schema_json["height"] = f"{height} px"
        else:
            warnings.append("Image dimensions (width/height) are missing from Schema.org ImageObject.")

        schema_json["representativeOfPage"] = representative_of_page

        # Creator / Author credit
        if creator_name:
            schema_json["creator"] = {
                "@type": creator_type if creator_type in ["Person", "Organization"] else "Organization",
                "name": creator_name,
            }
            schema_json["creditText"] = creator_name
            schema_json["copyrightNotice"] = f"© {datetime.now(timezone.utc).year} {creator_name}"

        # Google Images Licensable Badge prerequisites
        has_licensing_badge = bool(license_url and acquire_license_page)
        if license_url:
            schema_json["license"] = license_url
        if acquire_license_page:
            schema_json["acquireLicensePage"] = acquire_license_page

        if not has_licensing_badge:
            if not license_url:
                warnings.append("Missing 'license' URL for Google Images Licensable badge.")
            if not acquire_license_page:
                warnings.append("Missing 'acquireLicensePage' URL for Google Images Licensable badge.")

        # Entities in image
        if about_entities:
            schema_json["about"] = [
                {"@type": "Thing", "name": ent} for ent in about_entities
            ]

        # Embed snippet
        json_str = json.dumps(schema_json, indent=2)
        html_snippet = f'<script type="application/ld+json">\n{json_str}\n</script>'

        return ImageSchemaGenResponse(
            schema_json_ld=schema_json,
            schema_snippet_html=html_snippet,
            has_licensing_badge_markup=has_licensing_badge,
            validation_warnings=warnings,
        )

    # --------------------------------------------------------------------------
    # 7. Comprehensive Visual Search Audit
    # --------------------------------------------------------------------------

    def audit_visual_search(
        self,
        request: VisualSearchAuditRequest,
    ) -> VisualSearchAuditResponse:
        """
        Execute comprehensive visual search readiness audit for Google Lens, Discover & Images.
        """
        # 1. Resolution & Discover
        res_res = self.audit_resolution_and_aspect_ratio(
            width=request.image_width or 1200,
            height=request.image_height or 800,
            has_max_preview_large=request.max_image_preview_large if request.max_image_preview_large is not None else True,
        )

        # 2. Semantic Co-occurrence
        cooc_res = self.audit_semantic_co_occurrence(
            filename=request.image_url,
            alt_text=request.alt_text or "",
            caption=request.caption or "",
            target_keyword=request.target_keyword or "",
            heading=request.page_heading or "",
            surrounding_text=request.surrounding_text or "",
        )

        # 3. Entity Detection
        full_context = f"{request.target_keyword} {request.page_heading} {request.alt_text} {request.caption} {request.surrounding_text}"
        detected_entities = self.detect_visual_entities(
            text_context=full_context,
            target_keyword=request.target_keyword or "",
        )

        # 4. IPTC & SafeSearch Compliance
        safe_lic_res = self.audit_safesearch_and_licensing(
            text_context=full_context,
            license_url=request.license_url,
            creator_name=request.creator_name,
        )

        # 5. Schema Factor (max 15.0)
        schema_factor = 15.0 if request.has_image_schema else 0.0
        schema_warnings = []
        if not request.has_image_schema:
            schema_warnings.append("Schema.org ImageObject structured data is absent from page.")

        # Composite Score Calculation (0.0 to 100.0)
        resolution_factor = res_res["score"]
        co_occurrence_factor = cooc_res["co_occurrence_factor"]
        metadata_factor = safe_lic_res["metadata_factor"]
        compliance_factor = safe_lic_res["compliance_factor"]

        composite_score = round(
            resolution_factor + co_occurrence_factor + metadata_factor + schema_factor + compliance_factor,
            1,
        )
        composite_score = max(0.0, min(100.0, composite_score))

        # Readiness Tier Assignment
        if composite_score >= 85.0:
            tier = VisualReadinessTier.OPTIMAL
        elif composite_score >= 70.0:
            tier = VisualReadinessTier.ACCEPTABLE
        elif composite_score >= 50.0:
            tier = VisualReadinessTier.DEGRADED
        else:
            tier = VisualReadinessTier.CRITICAL

        # Aggregate prioritized recommendations
        all_recs: List[str] = []
        all_recs.extend(res_res["recommendations"])
        all_recs.extend(cooc_res["recommendations"])
        all_recs.extend(safe_lic_res["recommendations"])
        if not request.has_image_schema:
            all_recs.append("Implement Schema.org ImageObject structured data with contentUrl and licensing URLs.")

        # Deduplicate recommendations preserving order
        deduped_recs: List[str] = []
        for r in all_recs:
            if r not in deduped_recs:
                deduped_recs.append(r)

        readiness_score = VisualReadinessScore(
            composite_score=composite_score,
            tier=tier,
            resolution_factor=resolution_factor,
            co_occurrence_factor=co_occurrence_factor,
            metadata_factor=metadata_factor,
            schema_factor=schema_factor,
            compliance_factor=compliance_factor,
            recommendations=deduped_recs,
        )

        return VisualSearchAuditResponse(
            image_url=request.image_url,
            audit_timestamp=datetime.now(timezone.utc).isoformat(),
            readiness=readiness_score,
            detected_entities=detected_entities,
            discover_eligible=res_res["discover_eligible"],
            safesearch_compliant=safe_lic_res["safesearch_compliant"],
            licensable_badge_eligible=safe_lic_res["licensable_badge_eligible"],
            co_occurrence_score=cooc_res["co_occurrence_score"],
        )

    # --------------------------------------------------------------------------
    # 8. Context Alignment & Semantic Optimization
    # --------------------------------------------------------------------------

    def align_context(
        self,
        request: ContextAlignmentRequest,
    ) -> ContextAlignmentResponse:
        """
        Evaluate and synthesize optimized filenames, alt text, and captions for context alignment.
        """
        cooc_audit = self.audit_semantic_co_occurrence(
            filename=request.filename,
            alt_text=request.alt_text,
            caption=request.caption or "",
            target_keyword=request.target_keyword,
            heading=request.heading or "",
            surrounding_text=request.surrounding_text or "",
        )

        # Synthesize optimized kebab-case filename
        clean_kw = re.sub(r"[^a-zA-Z0-9\s]", "", request.target_keyword.lower())
        tokens = [t for t in clean_kw.split() if t not in self.STOPWORDS][:5]
        if not tokens:
            tokens = ["visual", "asset"]
        optimized_filename = f"{'-'.join(tokens)}.webp"

        # Synthesize optimized accessible alt text
        heading_hint = f" featured in {request.heading}" if request.heading else ""
        optimized_alt_text = f"{request.target_keyword.title()}{heading_hint} showing detailed view"
        if len(optimized_alt_text) > 125:
            optimized_alt_text = optimized_alt_text[:122] + "..."

        # Synthesize optimized caption
        caption_context = request.heading or request.target_keyword
        optimized_caption = f"Figure: High-resolution overview of {caption_context.lower()} highlighting design aesthetics."

        return ContextAlignmentResponse(
            co_occurrence_score=cooc_audit["co_occurrence_score"],
            filename_score=cooc_audit["filename_score"],
            alt_text_score=cooc_audit["alt_text_score"],
            caption_score=cooc_audit["caption_score"],
            surrounding_text_score=cooc_audit["surrounding_text_score"],
            optimized_filename=optimized_filename,
            optimized_alt_text=optimized_alt_text,
            optimized_caption=optimized_caption,
            recommendations=cooc_audit["recommendations"],
        )

    # --------------------------------------------------------------------------
    # 9. Standards Catalog
    # --------------------------------------------------------------------------

    def get_standards_catalog(self) -> VisualSearchStandardsResponse:
        """
        Return authoritative Google Lens, Discover, and Visual Search specifications.
        """
        return VisualSearchStandardsResponse(
            google_discover_standards={
                "minimum_width_px": 1200,
                "supported_aspect_ratios": ["16:9", "4:3", "1:1"],
                "recommended_dimensions": "1200x675 (16:9) or 1200x900 (4:3)",
                "required_robots_directive": "max-image-preview:large",
                "content_rules": "Lead visual asset must not be a site logo or generic graphic; high aesthetic clarity required.",
            },
            google_lens_best_practices={
                "entity_recognition": "Clear focal subject with minimal visual clutter and high contrast against background.",
                "multisearch_readiness": "Annotate secondary visual attributes (color, pattern, material, style) in surrounding copy.",
                "ocr_clarity": "Embedded typography must be sharp, legible, and uncompressed.",
                "image_resolution": "Minimum 800x800px recommended for fine feature extraction.",
            },
            licensable_badge_requirements={
                "required_schema_type": "ImageObject",
                "required_properties": ["license", "acquireLicensePage"],
                "license_property_spec": "URL to a page that describes the license governing an image's use.",
                "acquire_license_page_spec": "URL to a page where a user can find information on how to license that image.",
                "iptc_embedded_fallback": "WebStatementOfRights (IPTC) and Licensor URL.",
            },
            safesearch_guidelines={
                "compliance_status": "Strict compliance required across Adult, Spoof, Medical, Violence, and Racy filters.",
                "enforcement": "Non-compliant assets are filtered out from Google Discover, Google Images SafeSearch, and Google Lens shopping.",
            },
            recommended_image_formats=[
                "WEBP (Lossy & Lossless)",
                "AVIF (Next-Gen Compression)",
                "SVG (Vector Graphics & Logos)",
                "JPEG (Progressive Baseline)",
            ],
        )
