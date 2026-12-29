"""Enterprise E-Commerce Product SEO, Merchant Center Free Listings & Schema Engine.

This module delivers end-to-end e-commerce product structured data auditing,
algorithmic GS1 GTIN checksum verification, title/description optimization,
Merchant Center fulfillment diagnostics (shipping + returns), and Schema.org
Product & ProductGroup JSON-LD synthesis.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    GTINValidationResult,
    ItemCondition,
    ProductAvailability,
    ProductReviewInput,
    ProductReturnPolicyInput,
    ProductSEOAuditRequest,
    ProductSEOAuditResponse,
    ProductSEOReadinessTier,
    ProductSchemaGenerateResponse,
    ProductShippingInput,
    ProductStandardsResponse,
    ProductTitleAuditResult,
    ProductVariantInput,
    ReturnFeesEnumeration,
    ReturnPolicyCategory,
)


class EnterpriseEcommerceProductEngine:
    """Enterprise engine for auditing and generating e-commerce product SEO data."""

    # Promotional spam keywords that trigger Google Shopping penalties in product titles
    PROMOTIONAL_SPAM_PATTERN = re.compile(
        r"\b(free\s+shipping|best\s+price|cheap|discount|buy\s+now|sale|lowest\s+price|100%\s+satisfaction|deal|special\s+offer)\b",
        re.IGNORECASE,
    )

    # Standard major ISO 4217 currencies
    VALID_CURRENCIES = {
        "USD", "EUR", "GBP", "CAD", "AUD", "JPY", "CHF", "CNY", "INR", "NZD",
        "SGD", "HKD", "SEK", "NOK", "DKK", "PLN", "MXN", "BRL", "ZAR", "AED"
    }

    # =========================================================================
    # 1. GS1 GTIN Algorithmic Checksum Validation
    # =========================================================================

    def validate_gtin(self, gtin: Optional[str]) -> GTINValidationResult:
        """Validates GS1 GTIN-8, GTIN-12 (UPC), GTIN-13 (EAN), and GTIN-14 using modulo 10."""
        if not gtin or not gtin.strip():
            return GTINValidationResult(
                raw_gtin=gtin or "",
                is_valid=False,
                format_type="INVALID",
                check_digit=None,
                actual_digit=None,
                issues=["Empty or whitespace GTIN provided."],
            )

        clean_gtin = re.sub(r"[\s\-]", "", gtin)

        if not clean_gtin.isdigit():
            return GTINValidationResult(
                raw_gtin=gtin,
                is_valid=False,
                format_type="INVALID",
                check_digit=None,
                actual_digit=None,
                issues=["GTIN contains non-numeric characters."],
            )

        length = len(clean_gtin)
        format_map = {
            8: "GTIN-8",
            12: "GTIN-12 (UPC)",
            13: "GTIN-13 (EAN)",
            14: "GTIN-14",
        }

        if length not in format_map:
            return GTINValidationResult(
                raw_gtin=gtin,
                is_valid=False,
                format_type="INVALID",
                check_digit=None,
                actual_digit=int(clean_gtin[-1]),
                issues=[f"Invalid GTIN length {length}. Expected 8, 12, 13, or 14 digits."],
            )

        format_type = format_map[length]
        data_digits = clean_gtin[:-1]
        actual_digit = int(clean_gtin[-1])

        # GS1 modulo-10 algorithm:
        # Starting from the digit immediately before the check digit (right-to-left),
        # multiply by 3, then 1, alternating.
        sum_val = sum(
            int(digit) * (3 if idx % 2 == 0 else 1)
            for idx, digit in enumerate(reversed(data_digits))
        )
        check_digit = (10 - (sum_val % 10)) % 10

        is_valid = check_digit == actual_digit
        issues = []
        if not is_valid:
            issues.append(
                f"Checksum mismatch: calculated check digit {check_digit}, but barcode ended with {actual_digit}."
            )

        return GTINValidationResult(
            raw_gtin=gtin,
            is_valid=is_valid,
            format_type=format_type,
            check_digit=check_digit,
            actual_digit=actual_digit,
            issues=issues,
        )

    # =========================================================================
    # 2. Product Title & Description SEO Audit
    # =========================================================================

    def audit_product_title(
        self, title: str, brand: Optional[str] = None
    ) -> ProductTitleAuditResult:
        """Audits product title against Google Shopping and Search Central best practices."""
        clean_title = title.strip()
        length = len(clean_title)

        has_brand = bool(brand and brand.strip() and brand.lower() in clean_title.lower())
        has_promotional_spam = bool(self.PROMOTIONAL_SPAM_PATTERN.search(clean_title))
        is_all_caps = length > 10 and clean_title.isupper()

        score = 100.0
        recommendations: List[str] = []

        if length < 25:
            score -= 30.0
            recommendations.append("Title is too brief (< 25 characters). Include brand, model, and key attributes.")
        elif length > 150:
            score -= 15.0
            recommendations.append("Title exceeds 150 characters; mobile SERPs and Shopping carousels may truncate it.")

        if brand and not has_brand:
            score -= 20.0
            recommendations.append(f"Include brand name '{brand}' at the beginning of the product title.")

        if has_promotional_spam:
            score -= 35.0
            recommendations.append("Remove promotional phrasing (e.g., 'Free Shipping', 'Sale'). Google Shopping penalizes marketing buzzwords.")

        if is_all_caps:
            score -= 25.0
            recommendations.append("Do not use ALL CAPS for product titles; use standard Title Case.")

        score = max(0.0, min(100.0, score))

        # Generate recommended title
        working_title = clean_title
        if is_all_caps:
            working_title = working_title.title()
        if has_promotional_spam:
            working_title = self.PROMOTIONAL_SPAM_PATTERN.sub("", working_title)
            working_title = re.sub(r"\s+", " ", working_title).strip()

        if brand and brand.strip() and not (brand.lower() in working_title.lower()):
            working_title = f"{brand.strip()} {working_title}"

        if len(working_title) > 150:
            working_title = working_title[:147].rstrip() + "..."

        return ProductTitleAuditResult(
            title=clean_title,
            length=length,
            has_brand=has_brand,
            has_promotional_spam=has_promotional_spam,
            is_all_caps=is_all_caps,
            score=round(score, 1),
            optimized_title=working_title,
            recommendations=recommendations,
        )

    # =========================================================================
    # 3. Factor Audits: Metadata, Offers, Fulfillment, Social Proof, Identifiers
    # =========================================================================

    def audit_core_metadata(
        self, request: ProductSEOAuditRequest, title_audit: ProductTitleAuditResult
    ) -> Tuple[float, List[str]]:
        """Audits core product metadata: title, description, brand, and images."""
        score = 100.0
        warnings: List[str] = []

        # Title influence (40% of metadata score)
        title_penalty = (100.0 - title_audit.score) * 0.40
        score -= title_penalty

        # Description audit
        desc_len = len(request.description.strip())
        if desc_len < 100:
            score -= 25.0
            warnings.append("Product description is too thin (< 100 chars). Expand with specs, materials, and benefits.")
        elif desc_len > 3000:
            score -= 10.0
            warnings.append("Product description is excessively long (> 3000 chars); condense core value proposition.")

        # Brand audit
        if not request.brand or not request.brand.strip():
            score -= 20.0
            warnings.append("Missing brand or manufacturer; required for rich product entity resolution.")

        # Image audit
        if not request.image_urls:
            score -= 30.0
            warnings.append("Missing product image URLs; image is mandatory for Google Product Rich Results.")
        elif len(request.image_urls) == 1:
            warnings.append("Only 1 product image provided; providing 3+ images (angles, context) increases Shopping CTR.")

        return max(0.0, min(100.0, round(score, 1))), warnings

    def audit_pricing_and_offers(
        self, request: ProductSEOAuditRequest
    ) -> Tuple[float, List[str]]:
        """Audits price validity, currency format, stock availability, and expiration date."""
        score = 100.0
        warnings: List[str] = []

        # Price validation
        if request.price <= 0.0:
            score -= 40.0
            warnings.append(f"Invalid offer price {request.price}; must be a strictly positive numerical value.")

        # Currency validation
        curr = request.price_currency.strip().upper()
        if curr not in self.VALID_CURRENCIES:
            score -= 20.0
            warnings.append(f"Currency '{request.price_currency}' is not a recognized major ISO 4217 3-letter currency code.")

        # Availability validation
        avail = request.availability.value if hasattr(request.availability, "value") else str(request.availability)
        if not avail.startswith("https://schema.org/"):
            score -= 15.0
            warnings.append(f"Availability '{avail}' does not use official Schema.org URI namespace.")

        # priceValidUntil validation
        if request.price_valid_until:
            try:
                valid_date = datetime.strptime(request.price_valid_until.strip(), "%Y-%m-%d").date()
                today = datetime.now(timezone.utc).date()
                if valid_date < today:
                    score -= 25.0
                    warnings.append(f"priceValidUntil date '{request.price_valid_until}' is in the past; Google will flag pricing as stale.")
            except ValueError:
                score -= 15.0
                warnings.append(f"Invalid priceValidUntil format '{request.price_valid_until}'; must be YYYY-MM-DD.")
        else:
            score -= 10.0
            warnings.append("Missing priceValidUntil date. Supplying a future date is recommended for Google Price Drop alerts.")

        return max(0.0, min(100.0, round(score, 1))), warnings

    def audit_merchant_fulfillment(
        self,
        shipping: Optional[ProductShippingInput],
        return_policy: Optional[ProductReturnPolicyInput],
    ) -> Tuple[float, List[str]]:
        """Audits shipping details and return policy for Google Merchant Center free listings."""
        score = 100.0
        warnings: List[str] = []

        # Shipping evaluation (50% of fulfillment)
        if shipping is None:
            score -= 45.0
            warnings.append("Missing shipping details; required for Google Merchant Center Free Listings badge.")
        else:
            if shipping.max_transit_days < shipping.min_transit_days:
                score -= 15.0
                warnings.append("max_transit_days cannot be less than min_transit_days.")
            if shipping.max_handling_days < shipping.min_handling_days:
                score -= 10.0
                warnings.append("max_handling_days cannot be less than min_handling_days.")
            if shipping.shipping_rate < 0.0:
                score -= 15.0
                warnings.append("shipping_rate cannot be negative.")

        # Return policy evaluation (50% of fulfillment)
        if return_policy is None:
            score -= 45.0
            warnings.append("Missing merchantReturnPolicy; required for Google Free Returns badge.")
        else:
            cat_val = return_policy.return_policy_category.value if hasattr(return_policy.return_policy_category, "value") else str(return_policy.return_policy_category)
            if "FiniteReturnWindow" in cat_val and return_policy.merchant_return_days < 14:
                score -= 15.0
                warnings.append("merchant_return_days is under 14 days; Google Merchant Center favors 30+ day return policies.")
            if return_policy.return_shipping_fee is not None and return_policy.return_shipping_fee < 0.0:
                score -= 10.0
                warnings.append("return_shipping_fee cannot be negative.")

        return max(0.0, min(100.0, round(score, 1))), warnings

    def audit_social_proof(
        self,
        rating_value: Optional[float],
        review_count: Optional[int],
        reviews: List[ProductReviewInput],
    ) -> Tuple[float, List[str]]:
        """Audits aggregate ratings and review snippets for star rating SERP snippets."""
        score = 100.0
        warnings: List[str] = []

        if rating_value is None and review_count is None and not reviews:
            # Neutral absence
            return 50.0, ["No ratings or customer reviews provided; product is ineligible for star rating rich snippets."]

        if rating_value is not None:
            if rating_value < 1.0 or rating_value > 5.0:
                score -= 40.0
                warnings.append(f"ratingValue {rating_value} out of range; must be between 1.0 and 5.0.")
            if review_count is None or review_count <= 0:
                score -= 25.0
                warnings.append("ratingValue specified without a valid positive reviewCount.")

        if review_count is not None and rating_value is None:
            score -= 30.0
            warnings.append("reviewCount specified without an average ratingValue.")

        if reviews:
            for idx, rev in enumerate(reviews):
                if rev.review_rating < 1.0 or rev.review_rating > 5.0:
                    score -= 15.0
                    warnings.append(f"Review #{idx+1} has invalid rating {rev.review_rating}.")
                if not rev.author or not rev.author.strip():
                    score -= 10.0
                    warnings.append(f"Review #{idx+1} is missing an author name.")

        return max(0.0, min(100.0, round(score, 1))), warnings

    def audit_identifiers(
        self,
        brand: Optional[str],
        gtin_result: Optional[GTINValidationResult],
        mpn: Optional[str],
        sku: Optional[str],
    ) -> Tuple[float, List[str]]:
        """Audits global trade identifiers (GTIN, MPN, SKU) and brand attribution."""
        score = 100.0
        warnings: List[str] = []

        has_brand = bool(brand and brand.strip())
        has_valid_gtin = bool(gtin_result and gtin_result.is_valid)
        has_mpn = bool(mpn and mpn.strip())
        has_sku = bool(sku and sku.strip())

        if has_valid_gtin and has_brand:
            score = 100.0
        elif has_valid_gtin:
            score = 85.0
            warnings.append("Valid GTIN provided, but brand name is missing.")
        elif has_brand and has_mpn:
            score = 75.0
            warnings.append("No valid GTIN provided. Falling back to Brand + MPN combination.")
        elif has_brand or has_mpn:
            score = 50.0
            warnings.append("Insufficient product identifiers; Google requires either a valid GTIN or both Brand and MPN.")
        else:
            score = 10.0
            warnings.append("Critical: No GTIN, Brand, or MPN provided. Disqualifies product from Google Shopping catalog matching.")

        if gtin_result and not gtin_result.is_valid and gtin_result.raw_gtin:
            warnings.extend(gtin_result.issues)

        if not has_sku:
            score -= 5.0
            warnings.append("Missing internal SKU; recommended for merchant inventory tracking.")

        return max(0.0, min(100.0, round(score, 1))), warnings

    # =========================================================================
    # 4. Composite Audit & Readiness Classification
    # =========================================================================

    def audit_product_seo(self, request: ProductSEOAuditRequest) -> ProductSEOAuditResponse:
        """Executes full comprehensive audit across all 5 dimensions."""
        gtin_result = self.validate_gtin(request.gtin) if request.gtin else None
        title_audit = self.audit_product_title(request.name, request.brand)

        core_score, core_warn = self.audit_core_metadata(request, title_audit)
        price_score, price_warn = self.audit_pricing_and_offers(request)
        fulfill_score, fulfill_warn = self.audit_merchant_fulfillment(request.shipping, request.return_policy)
        social_score, social_warn = self.audit_social_proof(request.rating_value, request.review_count, request.reviews)
        ident_score, ident_warn = self.audit_identifiers(request.brand, gtin_result, request.mpn, request.sku)

        # 5-Factor Weighted Composite:
        # Core Metadata (20%), Pricing & Offers (25%), Merchant Fulfillment (20%), Social Proof (20%), Identifiers (15%)
        composite = (
            (core_score * 0.20)
            + (price_score * 0.25)
            + (fulfill_score * 0.20)
            + (social_score * 0.20)
            + (ident_score * 0.15)
        )
        composite = round(max(0.0, min(100.0, composite)), 1)

        # Readiness Tier Assignment
        if composite >= 85.0:
            tier = ProductSEOReadinessTier.OPTIMAL
        elif composite >= 70.0:
            tier = ProductSEOReadinessTier.ACCEPTABLE
        elif composite >= 50.0:
            tier = ProductSEOReadinessTier.DEGRADED
        else:
            tier = ProductSEOReadinessTier.CRITICAL

        # Eligibility evaluation
        merchant_center_eligible = bool(price_score >= 70.0 and fulfill_score >= 70.0 and ident_score >= 60.0)
        rich_result_eligible = bool(core_score >= 60.0 and price_score >= 60.0 and (ident_score >= 70.0 or social_score >= 60.0))

        all_warnings: List[str] = []
        all_warnings.extend(title_audit.recommendations)
        all_warnings.extend(core_warn)
        all_warnings.extend(price_warn)
        all_warnings.extend(fulfill_warn)
        all_warnings.extend(social_warn)
        all_warnings.extend(ident_warn)

        prioritized_recs: List[str] = []
        if ident_score < 70.0:
            prioritized_recs.append("Add a verified GS1 GTIN-12 (UPC) or GTIN-13 (EAN) to enable Google Shopping catalog matching.")
        if fulfill_score < 70.0:
            prioritized_recs.append("Define structured shippingDetails and merchantReturnPolicy to qualify for Google Free Listings badges.")
        if price_score < 70.0:
            prioritized_recs.append("Fix pricing inconsistencies and supply a valid future priceValidUntil date.")
        if social_score < 60.0:
            prioritized_recs.append("Implement aggregateRating and customer reviews to display star ratings in Google search results.")
        if title_audit.score < 80.0:
            prioritized_recs.append(f"Optimize title: '{title_audit.optimized_title}'")

        return ProductSEOAuditResponse(
            composite_score=composite,
            readiness_tier=tier,
            core_metadata_factor=core_score,
            pricing_offer_factor=price_score,
            merchant_fulfillment_factor=fulfill_score,
            social_proof_factor=social_score,
            identifier_factor=ident_score,
            gtin_validation=gtin_result,
            title_audit=title_audit,
            merchant_center_eligible=merchant_center_eligible,
            rich_result_eligible=rich_result_eligible,
            warnings=all_warnings,
            prioritized_recommendations=prioritized_recs,
        )

    # =========================================================================
    # 5. Schema.org Product & ProductGroup JSON-LD Builder
    # =========================================================================

    def generate_product_schema(
        self, request: ProductSEOAuditRequest, include_script_tag: bool = True
    ) -> ProductSchemaGenerateResponse:
        """Synthesizes compliant Schema.org Product or ProductGroup JSON-LD."""
        gtin_result = self.validate_gtin(request.gtin) if request.gtin else None

        # Build base offer
        offer: Dict[str, Any] = {
            "@type": "Offer",
            "price": request.price,
            "priceCurrency": request.price_currency.strip().upper(),
            "availability": request.availability.value if hasattr(request.availability, "value") else str(request.availability),
            "itemCondition": request.item_condition.value if hasattr(request.item_condition, "value") else str(request.item_condition),
        }

        if request.price_valid_until:
            offer["priceValidUntil"] = request.price_valid_until.strip()

        if request.shipping:
            offer["shippingDetails"] = {
                "@type": "OfferShippingDetails",
                "shippingRate": {
                    "@type": "MonetaryAmount",
                    "value": request.shipping.shipping_rate,
                    "currency": request.shipping.shipping_currency,
                },
                "shippingDestination": {
                    "@type": "DefinedRegion",
                    "addressCountry": request.shipping.shipping_destination_country,
                },
                "deliveryTime": {
                    "@type": "ShippingDeliveryTime",
                    "handlingTime": {
                        "@type": "QuantitativeValue",
                        "minValue": request.shipping.min_handling_days,
                        "maxValue": request.shipping.max_handling_days,
                        "unitCode": "d",
                    },
                    "transitTime": {
                        "@type": "QuantitativeValue",
                        "minValue": request.shipping.min_transit_days,
                        "maxValue": request.shipping.max_transit_days,
                        "unitCode": "d",
                    },
                },
            }

        if request.return_policy:
            policy_dict: Dict[str, Any] = {
                "@type": "MerchantReturnPolicy",
                "applicableCountry": request.return_policy.applicable_country,
                "returnPolicyCategory": (
                    request.return_policy.return_policy_category.value
                    if hasattr(request.return_policy.return_policy_category, "value")
                    else str(request.return_policy.return_policy_category)
                ),
                "merchantReturnDays": request.return_policy.merchant_return_days,
                "returnFees": (
                    request.return_policy.return_fees.value
                    if hasattr(request.return_policy.return_fees, "value")
                    else str(request.return_policy.return_fees)
                ),
                "refundType": request.return_policy.refund_type,
            }
            if request.return_policy.return_shipping_fee is not None:
                policy_dict["returnShippingFeesAmount"] = {
                    "@type": "MonetaryAmount",
                    "value": request.return_policy.return_shipping_fee,
                    "currency": request.price_currency.strip().upper(),
                }
            offer["hasMerchantReturnPolicy"] = policy_dict

        rich_features = ["Basic Product Snippet", "Offer Price & Stock"]
        if request.shipping:
            rich_features.append("Shipping Delivery Time")
        if request.return_policy:
            rich_features.append("Merchant Return Policy")

        # Base product dictionary
        is_variant_group = bool(request.variants)
        schema_type = "ProductGroup" if is_variant_group else "Product"

        root: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": schema_type,
            "name": request.name.strip(),
            "description": request.description.strip(),
        }

        if request.image_urls:
            root["image"] = request.image_urls

        if request.brand and request.brand.strip():
            root["brand"] = {
                "@type": "Brand",
                "name": request.brand.strip(),
            }

        if request.category:
            root["category"] = request.category.strip()

        if request.sku:
            root["sku"] = request.sku.strip()

        if request.mpn:
            root["mpn"] = request.mpn.strip()

        # Add GTIN to root if single product
        if not is_variant_group and gtin_result and gtin_result.is_valid:
            gtin_key_map = {
                "GTIN-8": "gtin8",
                "GTIN-12 (UPC)": "gtin12",
                "GTIN-13 (EAN)": "gtin13",
                "GTIN-14": "gtin14",
            }
            root[gtin_key_map.get(gtin_result.format_type, "gtin")] = request.gtin.strip()
            rich_features.append("GS1 GTIN Catalog Match")

        # AggregateRating
        if request.rating_value is not None and request.review_count is not None and request.review_count > 0:
            root["aggregateRating"] = {
                "@type": "AggregateRating",
                "ratingValue": request.rating_value,
                "reviewCount": request.review_count,
            }
            rich_features.append("Aggregate Star Rating")

        # Reviews
        if request.reviews:
            review_nodes = []
            for rev in request.reviews:
                node: Dict[str, Any] = {
                    "@type": "Review",
                    "author": {
                        "@type": "Person",
                        "name": rev.author.strip(),
                    },
                    "reviewRating": {
                        "@type": "Rating",
                        "ratingValue": rev.review_rating,
                        "bestRating": 5,
                    },
                }
                if rev.review_body:
                    node["reviewBody"] = rev.review_body.strip()
                if rev.date_published:
                    node["datePublished"] = rev.date_published.strip()
                review_nodes.append(node)
            root["review"] = review_nodes
            rich_features.append("Customer Review Snippets")

        # Variants vs Single Product
        if is_variant_group:
            varies_by_set = set()
            has_variants = []
            for var in request.variants:
                var_dict: Dict[str, Any] = {
                    "@type": "Product",
                    "name": var.name.strip(),
                    "offers": {
                        "@type": "Offer",
                        "price": var.price,
                        "priceCurrency": var.price_currency.strip().upper(),
                        "availability": var.availability.value if hasattr(var.availability, "value") else str(var.availability),
                    },
                }
                if var.sku:
                    var_dict["sku"] = var.sku.strip()
                if var.image_url:
                    var_dict["image"] = var.image_url.strip()
                if var.color:
                    var_dict["color"] = var.color.strip()
                    varies_by_set.add("https://schema.org/color")
                if var.size:
                    var_dict["size"] = var.size.strip()
                    varies_by_set.add("https://schema.org/size")
                if var.material:
                    var_dict["material"] = var.material.strip()
                    varies_by_set.add("https://schema.org/material")

                if var.gtin:
                    var_gtin = self.validate_gtin(var.gtin)
                    if var_gtin.is_valid:
                        gtin_key_map = {
                            "GTIN-8": "gtin8",
                            "GTIN-12 (UPC)": "gtin12",
                            "GTIN-13 (EAN)": "gtin13",
                            "GTIN-14": "gtin14",
                        }
                        var_dict[gtin_key_map.get(var_gtin.format_type, "gtin")] = var.gtin.strip()

                has_variants.append(var_dict)

            root["variesBy"] = sorted(list(varies_by_set)) if varies_by_set else ["https://schema.org/name"]
            root["hasVariant"] = has_variants
            rich_features.append("Multi-Variant Product Carousel")
        else:
            root["offers"] = offer

        json_str = json.dumps(root, indent=2, ensure_ascii=False)
        formatted_snippet = (
            f'<script type="application/ld+json">\n{json_str}\n</script>'
            if include_script_tag
            else json_str
        )

        return ProductSchemaGenerateResponse(
            schema_type=schema_type,
            schema_payload=root,
            formatted_snippet=formatted_snippet,
            rich_result_features=rich_features,
        )

    # =========================================================================
    # 6. Authoritative Standards Catalog
    # =========================================================================

    def get_standards_catalog(self) -> ProductStandardsResponse:
        """Returns authoritative specifications for Google Merchant Center and Product Rich Results."""
        return ProductStandardsResponse(
            rich_results_spec={
                "search_engine": "Google Search Central",
                "documentation_url": "https://developers.google.com/search/docs/appearance/structured-data/product",
                "mandatory_fields": ["name", "image", "offers (or aggregateRating or review)"],
                "recommended_fields": ["brand", "gtin", "mpn", "sku", "priceValidUntil", "itemCondition"],
                "rich_badges": [
                    "Star rating snippet",
                    "Price drop alert badge",
                    "In stock / Out of stock indicator",
                    "Shipping speed label",
                    "Return window badge (e.g. Free 30-day returns)",
                ],
            },
            merchant_center_free_listings={
                "program": "Google Merchant Center Free Listings",
                "documentation_url": "https://support.google.com/merchants/answer/7387904",
                "fulfillment_requirements": {
                    "shippingDetails": "Requires shippingRate, destination country, and transitTime (delivery days).",
                    "merchantReturnPolicy": "Requires returnPolicyCategory, merchantReturnDays, and returnFees.",
                },
                "identifier_matching": "Products with valid GS1 GTINs receive preferential indexing in Google Shopping carousels.",
            },
            gtin_standards={
                "standards_organization": "GS1",
                "documentation_url": "https://www.gs1.org/standards/barcodes",
                "supported_formats": [
                    "GTIN-8: 8 digits, small retail packages",
                    "GTIN-12 (UPC-A): 12 digits, North American standard",
                    "GTIN-13 (EAN-13): 13 digits, Global standard",
                    "GTIN-14: 14 digits, wholesale packaging & cartons",
                ],
                "algorithm": "Modulo 10 with alternating weights (3 for odd indices from right, 1 for even).",
            },
            variant_group_rules={
                "type": "ProductGroup",
                "variesBy_properties": [
                    "https://schema.org/color",
                    "https://schema.org/size",
                    "https://schema.org/material",
                    "https://schema.org/pattern",
                ],
                "child_nodes": "Each variant must be a child Product node inside hasVariant array with its own specific price and SKU.",
            },
        )
