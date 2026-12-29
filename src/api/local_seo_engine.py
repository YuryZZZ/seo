"""Local SEO, NAP Consistency, Multi-Location Schema & Geo-Targeting Engine (TASK-109).

Provides enterprise-grade algorithms for:
- Normalizing Name, Address, and Phone (NAP) attributes across web platforms
- Cross-directory citation consistency auditing and discrepancy attribution
- Google-compliant Schema.org LocalBusiness JSON-LD markup synthesis and validation
- Multi-location / geo-targeted landing page relevance and doorway cannibalization diagnostics
- Authoritative Local SEO & Google Local Pack standards catalog
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    CitationSource,
    DayOfWeek,
    GeoCoordinatesItem,
    LocalBusinessSchemaRequest,
    LocalBusinessSchemaResponse,
    LocalBusinessType,
    LocalDayOfWeek,
    LocalPageAuditRequest,
    LocalPageAuditResponse,
    LocalStandardsResponse,
    NAPAuditRequest,
    NAPAuditResponse,
    NAPDiscrepancy,
    NAPLocation,
    OpeningHoursItem,
    PostalAddressItem,
)

logger = logging.getLogger(__name__)

# Common street type abbreviations map
STREET_ABBREVIATIONS: Dict[str, str] = {
    "street": "st",
    "avenue": "ave",
    "boulevard": "blvd",
    "road": "rd",
    "drive": "dr",
    "lane": "ln",
    "court": "ct",
    "place": "pl",
    "circle": "cir",
    "parkway": "pkwy",
    "highway": "hwy",
    "way": "way",
    "terrace": "ter",
    "suite": "ste",
    "apartment": "apt",
    "unit": "ste",
    "room": "rm",
    "building": "bldg",
    "floor": "fl",
}

# Directional abbreviations map
DIRECTIONALS: Dict[str, str] = {
    "north": "n",
    "south": "s",
    "east": "e",
    "west": "w",
    "northeast": "ne",
    "northwest": "nw",
    "southeast": "se",
    "southwest": "sw",
}

# US State name to two-letter abbreviation map
US_STATES: Dict[str, str] = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca",
    "colorado": "co", "connecticut": "ct", "delaware": "de", "florida": "fl", "georgia": "ga",
    "hawaii": "hi", "idaho": "id", "illinois": "il", "indiana": "in", "iowa": "ia",
    "kansas": "ks", "kentucky": "ky", "louisiana": "la", "maine": "me", "maryland": "md",
    "massachusetts": "ma", "michigan": "mi", "minnesota": "mn", "mississippi": "ms", "missouri": "mo",
    "montana": "mt", "nebraska": "ne", "nevada": "nv", "new hampshire": "nh", "new jersey": "nj",
    "new mexico": "nm", "new york": "ny", "north carolina": "nc", "north dakota": "nd", "ohio": "oh",
    "oklahoma": "ok", "oregon": "or", "pennsylvania": "pa", "rhode island": "ri", "south carolina": "sc",
    "south dakota": "sd", "tennessee": "tn", "texas": "tx", "utah": "ut", "vermont": "vt",
    "virginia": "va", "washington": "wa", "west virginia": "wv", "wisconsin": "wi", "wyoming": "wy",
    "district of columbia": "dc",
}

# Corporate legal suffix tokens to strip during fuzzy business name comparison
CORPORATE_SUFFIXES: Set[str] = {
    "llc", "inc", "incorporated", "corp", "corporation", "ltd", "limited",
    "co", "company", "pc", "pllc", "pa", "llp", "gmbh", "sa",
}


class LocalSeoEngine:
    """Enterprise Local SEO, NAP Consistency, and Schema.org LocalBusiness Engine."""

    @staticmethod
    def normalize_phone(phone_raw: Optional[str]) -> Tuple[str, str]:
        """Normalize telephone number to digits-only and standard US/international display format.

        Returns:
            Tuple of (raw_digits, formatted_phone)
        """
        if not phone_raw:
            return "", ""
        digits = re.sub(r"\D", "", phone_raw)
        # If US number with leading 1, strip for 10-digit comparison
        if len(digits) == 11 and digits.startswith("1"):
            clean_digits = digits[1:]
        else:
            clean_digits = digits

        if len(clean_digits) == 10:
            formatted = f"({clean_digits[:3]}) {clean_digits[3:6]}-{clean_digits[6:]}"
            e164 = f"+1{clean_digits}"
        else:
            formatted = phone_raw.strip()
            e164 = f"+{digits}" if digits else phone_raw.strip()

        return clean_digits, formatted

    @staticmethod
    def normalize_street_address(street_raw: Optional[str]) -> str:
        """Standardize street address components, abbreviations, and directionals."""
        if not street_raw:
            return ""
        # Lowercase, replace punctuation with spaces
        cleaned = re.sub(r"[^\w\s]", " ", street_raw.lower())
        tokens = cleaned.split()
        normalized_tokens: List[str] = []
        for t in tokens:
            if t in STREET_ABBREVIATIONS:
                normalized_tokens.append(STREET_ABBREVIATIONS[t])
            elif t in DIRECTIONALS:
                normalized_tokens.append(DIRECTIONALS[t])
            else:
                normalized_tokens.append(t)
        return " ".join(normalized_tokens)

    @staticmethod
    def normalize_business_name(name_raw: Optional[str]) -> str:
        """Normalize business name for fuzzy comparison by removing legal entity suffixes."""
        if not name_raw:
            return ""
        cleaned = re.sub(r"[^\w\s]", " ", name_raw.lower())
        tokens = [t for t in cleaned.split() if t not in CORPORATE_SUFFIXES]
        return " ".join(tokens)

    @staticmethod
    def normalize_region(region_raw: Optional[str]) -> str:
        """Normalize state or province to lowercase 2-letter postal abbreviation."""
        if not region_raw:
            return ""
        reg = region_raw.strip().lower()
        return US_STATES.get(reg, reg)

    @staticmethod
    def normalize_postal_code(zip_raw: Optional[str]) -> str:
        """Extract first 5 digits of standard US postal code."""
        if not zip_raw:
            return ""
        digits = re.sub(r"\D", "", zip_raw)
        return digits[:5] if len(digits) >= 5 else zip_raw.strip().lower()

    @staticmethod
    def normalize_website(url_raw: Optional[str]) -> str:
        """Normalize website URL for parity matching."""
        if not url_raw:
            return ""
        url = url_raw.strip().lower()
        url = re.sub(r"^https?://", "", url)
        url = re.sub(r"^www\.", "", url)
        return url.rstrip("/")

    def audit_nap_consistency(self, request: NAPAuditRequest) -> NAPAuditResponse:
        """Audit Name, Address, Phone consistency across citation directory listings."""
        canonical = request.canonical_location
        c_digits, c_phone_fmt = self.normalize_phone(canonical.phone)
        c_norm_name = self.normalize_business_name(canonical.name)
        c_norm_street = self.normalize_street_address(canonical.address.street_address)
        c_norm_city = canonical.address.locality.strip().lower()
        c_norm_state = self.normalize_region(canonical.address.region)
        c_norm_zip = self.normalize_postal_code(canonical.address.postal_code)
        c_norm_site = self.normalize_website(canonical.website)

        canonical_normalized = {
            "name": canonical.name,
            "normalized_name": c_norm_name,
            "phone": c_phone_fmt,
            "phone_digits": c_digits,
            "street_address": canonical.address.street_address,
            "normalized_street": c_norm_street,
            "locality": canonical.address.locality,
            "region": c_norm_state.upper(),
            "postal_code": c_norm_zip,
            "country": canonical.address.country.upper(),
            "website": canonical.website,
        }

        total_citations = len(request.citations)
        if total_citations == 0:
            return NAPAuditResponse(
                canonical_normalized=canonical_normalized,
                total_citations_checked=0,
                consistent_citations_count=0,
                discrepancies=[],
                consistency_score=100.0,
                health_status="OPTIMAL",
                recommendations=["No external directory citations provided to audit. Submit citations to verify NAP parity."],
            )

        all_discrepancies: List[NAPDiscrepancy] = []
        consistent_count = 0
        total_citation_penalties = 0.0

        for cit in request.citations:
            plat = cit.platform_name
            loc = cit.location
            cit_discrepancies: List[NAPDiscrepancy] = []
            citation_penalty = 0.0

            # 1. Phone check (Critical)
            cit_digits, _ = self.normalize_phone(loc.phone)
            if c_digits and cit_digits and c_digits != cit_digits:
                cit_discrepancies.append(
                    NAPDiscrepancy(
                        platform_name=plat,
                        field_name="phone",
                        canonical_value=canonical.phone,
                        citation_value=loc.phone,
                        severity="critical",
                        remediation=f"Update phone number on {plat} to match canonical {c_phone_fmt}.",
                    )
                )
                citation_penalty += 30.0

            # 2. Name check (High)
            cit_norm_name = self.normalize_business_name(loc.name)
            if c_norm_name and cit_norm_name and c_norm_name != cit_norm_name:
                cit_discrepancies.append(
                    NAPDiscrepancy(
                        platform_name=plat,
                        field_name="name",
                        canonical_value=canonical.name,
                        citation_value=loc.name,
                        severity="high",
                        remediation=f"Standardize business name on {plat} to '{canonical.name}'.",
                    )
                )
                citation_penalty += 25.0

            # 3. Locality / City check (Critical)
            cit_city = loc.address.locality.strip().lower()
            if c_norm_city and cit_city and c_norm_city != cit_city:
                cit_discrepancies.append(
                    NAPDiscrepancy(
                        platform_name=plat,
                        field_name="locality",
                        canonical_value=canonical.address.locality,
                        citation_value=loc.address.locality,
                        severity="critical",
                        remediation=f"Correct locality on {plat} from '{loc.address.locality}' to '{canonical.address.locality}'.",
                    )
                )
                citation_penalty += 25.0

            # 4. Street Address check (High)
            cit_norm_street = self.normalize_street_address(loc.address.street_address)
            if c_norm_street and cit_norm_street and c_norm_street != cit_norm_street:
                cit_discrepancies.append(
                    NAPDiscrepancy(
                        platform_name=plat,
                        field_name="street_address",
                        canonical_value=canonical.address.street_address,
                        citation_value=loc.address.street_address,
                        severity="high",
                        remediation=f"Standardize street address on {plat} to '{canonical.address.street_address}'.",
                    )
                )
                citation_penalty += 20.0

            # 5. Region / State check (Medium)
            cit_state = self.normalize_region(loc.address.region)
            if c_norm_state and cit_state and c_norm_state != cit_state:
                cit_discrepancies.append(
                    NAPDiscrepancy(
                        platform_name=plat,
                        field_name="region",
                        canonical_value=canonical.address.region,
                        citation_value=loc.address.region,
                        severity="medium",
                        remediation=f"Update state/region on {plat} to '{canonical.address.region}'.",
                    )
                )
                citation_penalty += 10.0

            # 6. Postal Code check (Medium)
            cit_zip = self.normalize_postal_code(loc.address.postal_code)
            if c_norm_zip and cit_zip and c_norm_zip != cit_zip:
                cit_discrepancies.append(
                    NAPDiscrepancy(
                        platform_name=plat,
                        field_name="postal_code",
                        canonical_value=canonical.address.postal_code,
                        citation_value=loc.address.postal_code,
                        severity="medium",
                        remediation=f"Correct postal code on {plat} to '{canonical.address.postal_code}'.",
                    )
                )
                citation_penalty += 10.0

            # 7. Website check (Low)
            if canonical.website and loc.website:
                cit_site = self.normalize_website(loc.website)
                if c_norm_site and cit_site and c_norm_site != cit_site:
                    cit_discrepancies.append(
                        NAPDiscrepancy(
                            platform_name=plat,
                            field_name="website",
                            canonical_value=canonical.website,
                            citation_value=loc.website,
                            severity="low",
                            remediation=f"Point website URL on {plat} to '{canonical.website}'.",
                        )
                    )
                    citation_penalty += 5.0

            if not cit_discrepancies:
                consistent_count += 1
            else:
                all_discrepancies.extend(cit_discrepancies)

            total_citation_penalties += min(citation_penalty, 100.0)

        # Consistency score (0-100)
        avg_penalty = total_citation_penalties / total_citations
        score = max(0.0, min(100.0, 100.0 - avg_penalty))

        if score >= 90.0:
            health_status = "OPTIMAL"
        elif score >= 75.0:
            health_status = "ACCEPTABLE"
        elif score >= 50.0:
            health_status = "DEGRADED"
        else:
            health_status = "CRITICAL"

        recommendations: List[str] = []
        if all_discrepancies:
            critical_discrepancies = [d for d in all_discrepancies if d.severity == "critical"]
            if critical_discrepancies:
                recommendations.append(
                    f"Resolve {len(critical_discrepancies)} critical discrepancies (phone/city divergence) immediately to prevent Google Local 3-Pack rank suppression."
                )
            high_discrepancies = [d for d in all_discrepancies if d.severity == "high"]
            if high_discrepancies:
                recommendations.append(
                    f"Fix {len(high_discrepancies)} address/name mismatches across directories like {', '.join(set(d.platform_name for d in high_discrepancies))}."
                )
            recommendations.append(
                "Establish automated citation syndication or claim profiles on primary data aggregators (Data Axle, Neustar Localeze, Foursquare)."
            )
        else:
            recommendations.append("All audited citations match canonical NAP data with 100% parity.")

        return NAPAuditResponse(
            canonical_normalized=canonical_normalized,
            total_citations_checked=total_citations,
            consistent_citations_count=consistent_count,
            discrepancies=all_discrepancies,
            consistency_score=round(score, 1),
            health_status=health_status,
            recommendations=recommendations,
        )

    def generate_local_business_schema(
        self, request: LocalBusinessSchemaRequest
    ) -> LocalBusinessSchemaResponse:
        """Generate Google-compliant Schema.org LocalBusiness JSON-LD markup and validate eligibility."""
        validation_issues: List[str] = []

        # 1. Base mandatory fields
        type_str = request.business_type.value
        id_uri = request.id_uri or (request.url.rstrip("/") + "#localbusiness")

        json_ld: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": type_str,
            "@id": id_uri,
            "name": request.name,
            "url": request.url,
            "telephone": request.telephone,
        }

        # 2. Address
        addr = request.address
        if not addr.street_address or not addr.locality or not addr.region or not addr.postal_code:
            validation_issues.append("Incomplete PostalAddress: streetAddress, locality, region, and postalCode are required for Google Rich Results.")

        json_ld["address"] = {
            "@type": "PostalAddress",
            "streetAddress": addr.street_address,
            "addressLocality": addr.locality,
            "addressRegion": addr.region,
            "postalCode": addr.postal_code,
            "addressCountry": addr.country,
        }

        # 3. GeoCoordinates
        if request.geo:
            json_ld["geo"] = {
                "@type": "GeoCoordinates",
                "latitude": request.geo.latitude,
                "longitude": request.geo.longitude,
            }
        else:
            validation_issues.append("Missing GeoCoordinates: Latitude and longitude are strongly recommended for local map placement.")

        # 4. Opening Hours
        if request.opening_hours:
            hours_specs: List[Dict[str, Any]] = []
            for spec in request.opening_hours:
                hours_specs.append({
                    "@type": "OpeningHoursSpecification",
                    "dayOfWeek": [d.value for d in spec.day_of_week],
                    "opens": spec.opens,
                    "closes": spec.closes,
                })
            json_ld["openingHoursSpecification"] = hours_specs
        else:
            validation_issues.append("Missing openingHoursSpecification: Explicit business hours boost local search visibility.")

        # 5. Optional enhancements
        if request.description:
            json_ld["description"] = request.description
        if request.legal_name:
            json_ld["legalName"] = request.legal_name
        if request.alternate_name:
            json_ld["alternateName"] = request.alternate_name
        if request.email:
            json_ld["email"] = request.email
        if request.image:
            json_ld["image"] = request.image
        if request.price_range:
            json_ld["priceRange"] = request.price_range
        if request.currencies_accepted:
            json_ld["currenciesAccepted"] = request.currencies_accepted
        if request.payment_accepted:
            json_ld["paymentAccepted"] = ", ".join(request.payment_accepted)
        if request.area_served:
            json_ld["areaServed"] = request.area_served if len(request.area_served) > 1 else request.area_served[0]
        if request.has_map:
            json_ld["hasMap"] = request.has_map
        if request.same_as:
            json_ld["sameAs"] = request.same_as

        # Rich result eligibility check
        has_min_requirements = (
            bool(request.name)
            and bool(request.telephone)
            and bool(request.url)
            and bool(addr.street_address)
            and bool(addr.locality)
            and bool(addr.region)
            and bool(addr.postal_code)
        )

        # Completeness scoring (0-100)
        completeness = 50.0  # Baseline for valid minimum
        if request.geo:
            completeness += 15.0
        if request.opening_hours:
            completeness += 10.0
        if request.image:
            completeness += 5.0
        if request.description:
            completeness += 5.0
        if request.same_as:
            completeness += 5.0
        if request.has_map:
            completeness += 5.0
        if request.price_range:
            completeness += 5.0

        raw_script = f'<script type="application/ld+json">\n{json.dumps(json_ld, indent=2)}\n</script>'

        return LocalBusinessSchemaResponse(
            json_ld=json_ld,
            raw_html_script_tag=raw_script,
            rich_result_eligible=has_min_requirements,
            completeness_score=min(100.0, completeness),
            validation_issues=validation_issues,
        )

    def audit_local_landing_page(
        self, request: LocalPageAuditRequest
    ) -> LocalPageAuditResponse:
        """Audit geo-targeted / multi-location landing page for local relevance and doorway cannibalization."""
        city_lower = request.target_city.strip().lower()
        state_lower = request.target_state.strip().lower()
        state_code = US_STATES.get(state_lower, state_lower)

        # 1. Evaluate on-page keyword placement
        title_text = (request.title or "").lower()
        meta_text = (request.meta_description or "").lower()
        h1_text = (request.h1 or "").lower()
        body_text_lower = request.body_text.lower()

        keyword_in_title = city_lower in title_text
        keyword_in_meta = city_lower in meta_text
        keyword_in_h1 = city_lower in h1_text

        # First 100 words of body
        intro_words = body_text_lower.split()[:100]
        intro_text = " ".join(intro_words)
        keyword_in_intro = city_lower in intro_text

        # 2. Trust signals audit
        signals_found = {
            "has_nap_in_footer": request.has_nap_in_footer,
            "has_map_embed": request.has_map_embed,
            "has_local_schema": request.has_local_schema,
            "has_driving_directions": request.has_driving_directions,
            "has_local_landmarks": request.has_local_landmarks,
        }

        # 3. Boilerplate / Doorway page cannibalization check
        def tokenize_template(text: str, remove_city: str, remove_state: str) -> Set[str]:
            cleaned = re.sub(r"[^\w\s]", " ", text.lower())
            tokens = cleaned.split()
            return {t for t in tokens if t not in {remove_city, remove_state, state_code} and len(t) > 2}

        curr_tokens = tokenize_template(request.body_text, city_lower, state_lower)
        max_similarity = 0.0

        if request.other_location_pages_texts:
            for other_text in request.other_location_pages_texts:
                other_tokens = tokenize_template(other_text, city_lower, state_lower)
                if not curr_tokens or not other_tokens:
                    continue
                intersection = curr_tokens.intersection(other_tokens)
                union = curr_tokens.union(other_tokens)
                jaccard = (len(intersection) / len(union)) * 100.0 if union else 0.0
                if jaccard > max_similarity:
                    max_similarity = jaccard

        is_doorway_risk = max_similarity >= 70.0

        # 4. Readiness score calculation (0-100)
        score = 0.0
        if keyword_in_title:
            score += 15.0
        if keyword_in_meta:
            score += 10.0
        if keyword_in_h1:
            score += 15.0
        if keyword_in_intro:
            score += 10.0
        if request.has_nap_in_footer:
            score += 15.0
        if request.has_local_schema:
            score += 15.0
        if request.has_map_embed:
            score += 10.0
        if request.has_driving_directions:
            score += 5.0
        if request.has_local_landmarks:
            score += 5.0

        if is_doorway_risk:
            score = max(0.0, score - 30.0)

        # 5. Risk band
        if score >= 85.0 and not is_doorway_risk:
            risk_band = "OPTIMAL"
        elif score >= 70.0 and not is_doorway_risk:
            risk_band = "ACCEPTABLE"
        elif score >= 50.0:
            risk_band = "DEGRADED"
        else:
            risk_band = "CRITICAL"

        # 6. Issues and recommendations
        critical_issues: List[str] = []
        recommendations: List[str] = []

        if is_doorway_risk:
            critical_issues.append(
                f"Doorway Page Cannibalization Risk: Content is {max_similarity:.1f}% identical to other location landing pages. Google requires unique localized content per city."
            )
            recommendations.append(
                "Rewrite location page to include unique case studies, local customer testimonials, driving directions, and local staff bios rather than swapping city names."
            )

        if not keyword_in_title:
            critical_issues.append(f"Target city '{request.target_city}' is missing from the <title> tag.")
            recommendations.append(f"Update <title> to start with service and city (e.g. 'Roofing Repair in {request.target_city}, {request.target_state}').")

        if not keyword_in_h1:
            critical_issues.append(f"Target city '{request.target_city}' is missing from the primary H1 heading.")
            recommendations.append(f"Include target city in H1 heading.")

        if not request.has_local_schema:
            critical_issues.append("Missing Schema.org LocalBusiness structured data on this landing page.")
            recommendations.append("Embed LocalBusiness JSON-LD markup with explicit GeoCoordinates and PostalAddress.")

        if not request.has_nap_in_footer:
            recommendations.append("Add explicit, crawlable NAP (Name, Address, Phone) in the page footer or body.")

        if not request.has_map_embed:
            recommendations.append("Embed an interactive Google Maps iframe pointing to the business CID or Place ID.")

        if not request.has_driving_directions:
            recommendations.append("Add driving/transit directions from major regional highways or transit hubs.")

        return LocalPageAuditResponse(
            url=request.url,
            target_city=request.target_city,
            target_state=request.target_state,
            local_signals_found=signals_found,
            keyword_in_title=keyword_in_title,
            keyword_in_meta=keyword_in_meta,
            keyword_in_h1=keyword_in_h1,
            keyword_in_intro=keyword_in_intro,
            boilerplate_similarity_max=round(max_similarity, 1),
            is_doorway_risk=is_doorway_risk,
            local_readiness_score=round(score, 1),
            risk_band=risk_band,
            critical_issues=critical_issues,
            recommendations=recommendations,
        )

    @staticmethod
    def get_standards() -> LocalStandardsResponse:
        """Return authoritative Local SEO, Google Local Pack, and Schema.org standards."""
        return LocalStandardsResponse(
            ranking_factors={
                "relevance": "Degree to which a local Business Profile matches what a user is searching for. Enforced via detailed category selection, business descriptions, and on-page topical authority.",
                "distance": "Physical proximity between the searcher's geocoded location (or stated location query) and the business address. Cannot be manipulated artificially.",
                "prominence": "Authority of the business based on offline reputation, organic web mentions, directory citation consistency, review count, average star rating (>=4.5), and Google Knowledge Graph connections.",
            },
            schema_specifications={
                "recommended_type": "Use the most specific subtype available (e.g., LegalService, Dentist, HVACBusiness instead of generic LocalBusiness).",
                "mandatory_attributes": ["@type", "name", "telephone", "address (streetAddress, addressLocality, addressRegion, postalCode, addressCountry)"],
                "recommended_attributes": ["geo (latitude, longitude)", "openingHoursSpecification", "hasMap", "priceRange", "image", "sameAs"],
                "format": "JSON-LD embedded in a <script type='application/ld+json'> tag within <head> or <body>.",
            },
            nap_guidelines=[
                "Ensure 100% character-for-character consistency of business name, street address, and phone across Google Business Profile, Apple Maps, Bing Places, Yelp, and primary data aggregators.",
                "Always use a local telephone number with an authentic regional area code rather than an unverified 800 toll-free number.",
                "Do not keyword-stuff the business name field in Google Business Profile unless it is registered as your legal business name or DBA.",
                "Normalize suite and unit designations consistently across all citations (e.g. consistently 'Ste 200').",
            ],
            multi_location_rules=[
                "Never create templated doorway pages that simply swap city names in identical paragraph text (>70% duplicate content risk).",
                "Each multi-location landing page must feature distinct local customer reviews, localized imagery, regional staff bios, driving directions, and local landmarks.",
                "Maintain dedicated canonical URLs for each physical branch or primary service area (e.g. '/locations/denver/' vs '/locations/boulder/').",
                "Link each location landing page directly to its corresponding Google Business Profile CID place URL.",
            ],
        )
