"""
Enterprise News & Editorial Publishing SEO, Google Publisher Center & LiveBlog Engine.

This module implements comprehensive SEO, schema synthesis, and compliance auditing
for digital news publishers, adhering to Google News guidelines, Google Discover
requirements, Google Publisher Center policies, and W3C/Schema.org standards.
"""

from datetime import datetime, timezone
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from src.api.schemas import (
    LiveBlogGenerateRequest,
    LiveBlogGenerateResponse,
    LiveBlogUpdateInput,
    NewsArticleAuditRequest,
    NewsArticleType,
    NewsAuthorInput,
    NewsDiscoverAuditResult,
    NewsHeadlineAuditResult,
    NewsPaywallAccessType,
    NewsPaywallConfigInput,
    NewsPublisherInput,
    NewsSEOAuditResponse,
    NewsSEOReadinessTier,
    NewsSchemaGenerateRequest,
    NewsSchemaGenerateResponse,
    NewsStandardsResponse,
)


class EnterpriseNewsSEOEngine:
    """
    Enterprise engine for News SEO, Google Discover optimization,
    Schema.org NewsArticle & LiveBlogPosting generation, and paywall compliance.
    """

    CLICKBAIT_PATTERNS = [
        re.compile(r"\byou\s+won['’]?t\s+believe\b", re.IGNORECASE),
        re.compile(r"\bwill\s+blow\s+your\s+mind\b", re.IGNORECASE),
        re.compile(r"\bshocking\s+(truth|reason|secret|reveal)\b", re.IGNORECASE),
        re.compile(r"\bwhat\s+happens?\s+next\b", re.IGNORECASE),
        re.compile(r"\bsee\s+for\s+yourself\b", re.IGNORECASE),
        re.compile(r"\bthis\s+one\s+weird\s+trick\b", re.IGNORECASE),
        re.compile(r"\bnumber\s+\d+\s+will\b", re.IGNORECASE),
        re.compile(r"\bunbelievable\b", re.IGNORECASE),
        re.compile(r"\binsane\s+(trick|hack|secret)\b", re.IGNORECASE),
        re.compile(r"\bthe\s+real\s+reason\s+why\b", re.IGNORECASE),
    ]

    COMMON_ACRONYMS = {
        "US", "USA", "UK", "EU", "UN", "NATO", "NASA", "AI", "CEO", "CFO", "CTO",
        "GOP", "DNC", "FBI", "CIA", "DOJ", "AP", "AFP", "BBC", "CNN", "IMF", "WHO",
        "FDA", "SEC", "IRS", "MLB", "NBA", "NFL", "NHL", "FIFA", "EV", "iOS", "LLM"
    }

    DATELINE_REGEX = re.compile(
        r"^[A-Z\s.,'-]{2,40}(?:\s*\([A-Za-z\s.,'-]+\))?\s*(?:--|—|-|–)\s*",
        re.UNICODE
    )

    def parse_iso_datetime(self, dt_str: str) -> Optional[datetime]:
        """Parse an ISO 8601 string into a timezone-aware UTC datetime."""
        if not dt_str or not dt_str.strip():
            return None
        cleaned = dt_str.strip()
        try:
            # Handle trailing Z
            if cleaned.endswith("Z"):
                cleaned = cleaned[:-1] + "+00:00"
            dt = datetime.fromisoformat(cleaned)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            return dt
        except (ValueError, TypeError):
            return None

    def audit_freshness(
        self,
        date_published: str,
        date_modified: Optional[str] = None,
        dateline: Optional[str] = None,
        current_time: Optional[datetime] = None,
    ) -> Tuple[float, List[str], Dict[str, Any]]:
        """
        Audit article freshness, modification timeliness, and dateline structure.
        """
        score = 100.0
        warnings: List[str] = []
        now = current_time or datetime.now(timezone.utc)

        dt_pub = self.parse_iso_datetime(date_published)
        if not dt_pub:
            return 20.0, ["Invalid date_published ISO 8601 format."], {"age_hours": None, "is_fresh": False}

        # Check future timestamp
        diff_sec = (dt_pub - now).total_seconds()
        if diff_sec > 300.0:
            score -= 30.0
            warnings.append("date_published is set in the future; search crawlers reject future timestamps.")

        # Check date_modified consistency
        if date_modified:
            dt_mod = self.parse_iso_datetime(date_modified)
            if not dt_mod:
                score -= 15.0
                warnings.append("Invalid date_modified ISO 8601 format.")
            elif dt_mod < dt_pub:
                score -= 25.0
                warnings.append("date_modified cannot precede date_published.")

        # Calculate age
        age_hours = max(0.0, (now - dt_pub).total_seconds() / 3600.0)
        is_fresh = age_hours <= 48.0

        if age_hours <= 4.0:
            # Breaking news window
            score += 0.0  # Retains maximum freshness
        elif age_hours <= 24.0:
            score -= 5.0
        elif age_hours <= 48.0:
            score -= 20.0
            warnings.append("Article is approaching the 48-hour Google News Top Stories recency boundary.")
        else:
            score -= 50.0
            warnings.append(f"Article is {int(age_hours)} hours old; exceeds Google News 48-hour Top Stories freshness limit.")

        # Dateline validation
        has_valid_dateline = False
        if dateline and dateline.strip():
            if self.DATELINE_REGEX.match(dateline.strip()):
                has_valid_dateline = True
            else:
                score -= 10.0
                warnings.append(f"Dateline '{dateline}' does not match AP/Reuters standard style (e.g. 'WASHINGTON (AP) --').")
        else:
            score -= 10.0
            warnings.append("Missing journalistic dateline; recommended for hard news and wire service attribution.")

        final_score = max(0.0, min(100.0, round(score, 1)))
        diagnostics = {
            "age_hours": round(age_hours, 2),
            "is_fresh": is_fresh,
            "has_valid_dateline": has_valid_dateline,
        }
        return final_score, warnings, diagnostics

    def audit_headline(self, headline: str) -> NewsHeadlineAuditResult:
        """
        Audit headline quality, length, clickbait patterns, and journalistic clarity.
        """
        raw = headline.strip()
        char_count = len(raw)
        words = raw.split()
        word_count = len(words)

        score = 100.0
        flags: List[str] = []
        suggestions: List[str] = []
        clickbait_detected = False

        # Length diagnostics
        if char_count < 30:
            score -= 25.0
            flags.append(f"Headline is very short ({char_count} chars); lacking key context or entity specificity.")
            suggestions.append("Expand headline to 40-90 characters with primary subject and action.")
        elif char_count > 120:
            score -= 15.0
            flags.append(f"Headline is long ({char_count} chars); risk of truncation in mobile Google News and Discover.")
            suggestions.append("Trim headline below 110 characters to prevent mobile truncation.")

        if word_count < 5:
            score -= 15.0
            flags.append(f"Headline has only {word_count} words.")
        elif word_count > 18:
            score -= 10.0
            flags.append(f"Headline has {word_count} words; concise headlines achieve higher CTR.")

        # Clickbait pattern checks
        for pat in self.CLICKBAIT_PATTERNS:
            if pat.search(raw):
                clickbait_detected = True
                score -= 30.0
                flags.append(f"Clickbait phrase detected matching '{pat.pattern}'.")
                suggestions.append("Replace sensationalist curiosity-gap phrasing with clear factual reporting.")
                break

        # Excessive punctuation checks
        if re.search(r"!{2,}|\?{2,}|!\?|\?!", raw):
            score -= 15.0
            flags.append("Excessive emotional punctuation detected ('!!', '??', '!?').")
            suggestions.append("Remove sensational punctuation marks.")

        if raw.endswith("!"):
            score -= 10.0
            flags.append("Headline ends with an exclamation point; journalistic style discourages exclamation.")

        # ALL CAPS analysis
        caps_words = [w for w in words if w.isupper() and len(w) > 1 and w not in self.COMMON_ACRONYMS]
        if len(caps_words) >= 2:
            score -= 20.0
            flags.append(f"Excessive ALL CAPS words detected: {', '.join(caps_words)}.")
            suggestions.append("Normalize capitalization to sentence or title case.")

        # Question headline check
        if raw.endswith("?") and not raw.lower().startswith("how to"):
            score -= 10.0
            flags.append("Question headline detected; readers and Discover algorithms favor authoritative answers.")
            suggestions.append("Rephrase question headline into an assertive informative statement.")

        # Generate optimized headline suggestion
        clean_headline = raw
        for pat in self.CLICKBAIT_PATTERNS:
            clean_headline = pat.sub("", clean_headline)
        clean_headline = re.sub(r"[!?]+$", "", clean_headline).strip()
        # Fix all-caps words that are not acronyms
        tokens = clean_headline.split()
        normalized_tokens = [
            t.capitalize() if t.isupper() and len(t) > 1 and t not in self.COMMON_ACRONYMS else t
            for t in tokens
        ]
        optimized_headline = " ".join(normalized_tokens)
        if not optimized_headline:
            optimized_headline = raw

        final_score = max(0.0, min(100.0, round(score, 1)))
        return NewsHeadlineAuditResult(
            score=final_score,
            char_count=char_count,
            word_count=word_count,
            clickbait_detected=clickbait_detected,
            flags=flags,
            suggestions=suggestions,
            optimized_headline=optimized_headline,
        )

    def audit_discover_readiness(
        self,
        hero_image_url: Optional[str] = None,
        hero_image_width: Optional[int] = None,
        hero_image_height: Optional[int] = None,
        robots_meta: Optional[str] = None,
    ) -> NewsDiscoverAuditResult:
        """
        Audit article compatibility with Google Discover technical specifications.
        """
        score = 100.0
        flags: List[str] = []
        recommendations: List[str] = []

        max_image_preview_large = False
        resolution_compliant = False
        aspect_ratio_compliant = False

        # 1. Robots meta verification
        if robots_meta:
            meta_clean = robots_meta.lower()
            if "max-image-preview:large" in meta_clean:
                max_image_preview_large = True
            else:
                score -= 25.0
                flags.append("Missing 'max-image-preview:large' directive in robots meta tag.")
                recommendations.append("Add 'max-image-preview:large' to robots meta tag to allow high-res Discover cards.")
        else:
            score -= 25.0
            flags.append("Robots meta tag not specified; Google Discover requires 'max-image-preview:large'.")
            recommendations.append("Set <meta name='robots' content='max-image-preview:large'> in page header.")

        # 2. Hero image presence
        if not hero_image_url or not hero_image_url.strip():
            score -= 50.0
            flags.append("Missing lead/hero image URL; Google Discover feeds require high-quality visuals.")
            recommendations.append("Add a primary high-resolution hero image to the article.")
            return NewsDiscoverAuditResult(
                is_eligible=False,
                score=max(0.0, round(score, 1)),
                max_image_preview_large=max_image_preview_large,
                resolution_compliant=False,
                aspect_ratio_compliant=False,
                flags=flags,
                recommendations=recommendations,
            )

        # 3. Resolution check (Google Discover mandates width >= 1200px)
        if hero_image_width is not None:
            if hero_image_width >= 1200:
                resolution_compliant = True
            else:
                score -= 30.0
                flags.append(f"Hero image width is {hero_image_width}px; Google Discover requires minimum 1200px width.")
                recommendations.append("Provide a hero image that is at least 1200px wide.")
        else:
            score -= 20.0
            flags.append("Hero image width not provided; unable to verify 1200px Discover threshold.")
            recommendations.append("Explicitly specify hero image pixel dimensions.")

        # 4. Aspect ratio check (16:9, 4:3, or 1:1)
        if hero_image_width and hero_image_height and hero_image_height > 0:
            ratio = hero_image_width / hero_image_height
            # Allowed aspect ratios: 1:1 (~1.0), 4:3 (~1.33), 16:9 (~1.78)
            if 0.90 <= ratio <= 1.85:
                aspect_ratio_compliant = True
            else:
                score -= 15.0
                flags.append(f"Hero image aspect ratio ({round(ratio, 2)}:1) is outside optimal 16:9, 4:3, or 1:1 range.")
                recommendations.append("Crop hero image to standard 16:9 (e.g. 1200x675) or 4:3 (e.g. 1200x900) for Discover feeds.")
        else:
            score -= 10.0
            flags.append("Hero image height missing; cannot verify aspect ratio.")

        final_score = max(0.0, min(100.0, round(score, 1)))
        is_eligible = bool(hero_image_url and resolution_compliant and max_image_preview_large)

        return NewsDiscoverAuditResult(
            is_eligible=is_eligible,
            score=final_score,
            max_image_preview_large=max_image_preview_large,
            resolution_compliant=resolution_compliant,
            aspect_ratio_compliant=aspect_ratio_compliant,
            flags=flags,
            recommendations=recommendations,
        )

    def audit_editorial_eeat(
        self,
        author: Optional[NewsAuthorInput],
        publisher: Optional[NewsPublisherInput],
        original_sources: List[str],
        body_text: str,
        lead_paragraph: str,
    ) -> Tuple[float, List[str]]:
        """
        Audit journalistic E-E-A-T, byline transparency, and reporting depth.
        """
        score = 100.0
        warnings: List[str] = []

        # 1. Author transparency
        if not author:
            score -= 35.0
            warnings.append("Missing named author byline; Google News requires transparent individual attribution.")
        else:
            if not author.job_title:
                score -= 10.0
                warnings.append("Author missing journalistic title / editorial beat.")
            if not author.bio:
                score -= 10.0
                warnings.append("Author missing biographical credentials / expertise background.")
            if not author.same_as:
                score -= 10.0
                warnings.append("Author missing sameAs profile links (e.g. X/Twitter, LinkedIn, Muck Rack).")

        # 2. Publisher trust signals
        if not publisher:
            score -= 30.0
            warnings.append("Missing publisher organization entity.")
        else:
            if not publisher.masthead_url:
                score -= 8.0
                warnings.append("Publisher missing public editorial masthead URL.")
            if not publisher.corrections_policy_url:
                score -= 8.0
                warnings.append("Publisher missing transparent corrections policy URL.")
            if not publisher.ethics_policy_url:
                score -= 7.0
                warnings.append("Publisher missing editorial code of ethics policy URL.")
            if not publisher.fact_checking_policy_url:
                score -= 7.0
                warnings.append("Publisher missing fact-checking and verification standards URL.")

        # 3. Original reporting and depth
        body_words = len(body_text.split())
        if body_words < 200:
            score -= 25.0
            warnings.append(f"Article body is thin ({body_words} words); Google News favors original in-depth reporting.")
        elif body_words < 400:
            score -= 10.0
            warnings.append("Article body is under 400 words; consider expanding background and corroborating evidence.")

        # Check for quotes and original citations
        has_quotes = bool(re.search(r'["“][^"”]{10,250}["”]', body_text))
        if not has_quotes and not original_sources:
            score -= 15.0
            warnings.append("No direct quotes or primary source citations detected; original reporting signals are weak.")

        # Lede check (5W1H facts)
        lead_words = len(lead_paragraph.split())
        if lead_words < 15:
            score -= 10.0
            warnings.append("Lead paragraph is very short; ensure core facts (who, what, when, where) are established in the lede.")

        return max(0.0, min(100.0, round(score, 1))), warnings

    def audit_paywall_compliance(
        self,
        paywall_config: Optional[NewsPaywallConfigInput],
    ) -> Tuple[float, List[str]]:
        """
        Audit paywall markup and Google Flexible Sampling compliance.
        """
        score = 100.0
        warnings: List[str] = []

        if not paywall_config:
            # Freely accessible article
            return 100.0, []

        if not paywall_config.is_accessible_for_free:
            # Paywalled article
            selector = paywall_config.css_selector.strip()
            if not selector:
                score -= 40.0
                warnings.append("Paywall configured but css_selector is empty; Google requires explicit selector targeting.")
            elif not (selector.startswith(".") or selector.startswith("#")):
                score -= 15.0
                warnings.append(f"css_selector '{selector}' should start with '.' (class) or '#' (id).")

            if paywall_config.access_type == NewsPaywallAccessType.FREE:
                score -= 30.0
                warnings.append("Contradiction: is_accessible_for_free is False but access_type is 'Free'.")
        else:
            # Free article with paywall block
            if paywall_config.access_type in (NewsPaywallAccessType.SUBSCRIPTION_PAYWALL, NewsPaywallAccessType.HARD_PAYWALL):
                score -= 20.0
                warnings.append("Contradiction: is_accessible_for_free is True but access_type is a paid tier.")

        return max(0.0, min(100.0, round(score, 1))), warnings

    def audit_news_seo(self, request: NewsArticleAuditRequest) -> NewsSEOAuditResponse:
        """
        Perform end-to-end multi-factor News SEO and Google Discover audit.
        """
        # 1. Freshness & Dateline (20%)
        fresh_score, fresh_warn, fresh_diag = self.audit_freshness(
            request.date_published,
            request.date_modified,
            request.dateline,
        )

        # 2. Discover & Visual Assets (25%)
        discover_audit = self.audit_discover_readiness(
            request.hero_image_url,
            request.hero_image_width,
            request.hero_image_height,
            request.robots_meta,
        )
        discover_score = discover_audit.score

        # 3. Editorial E-E-A-T & Transparency (20%)
        eeat_score, eeat_warn = self.audit_editorial_eeat(
            request.author,
            request.publisher,
            request.original_sources,
            request.body_text,
            request.lead_paragraph,
        )

        # 4. Structured Data & Paywall Compliance (20%)
        paywall_score, paywall_warn = self.audit_paywall_compliance(request.paywall_config)

        # 5. Headline Integrity (15%)
        headline_audit = self.audit_headline(request.headline)
        headline_score = headline_audit.score

        # Composite score
        composite = (
            fresh_score * 0.20 +
            discover_score * 0.25 +
            eeat_score * 0.20 +
            paywall_score * 0.20 +
            headline_score * 0.15
        )
        composite = max(0.0, min(100.0, round(composite, 1)))

        # Tier assignment
        if composite >= 85.0:
            tier = NewsSEOReadinessTier.OPTIMAL
        elif composite >= 70.0:
            tier = NewsSEOReadinessTier.ACCEPTABLE
        elif composite >= 50.0:
            tier = NewsSEOReadinessTier.DEGRADED
        else:
            tier = NewsSEOReadinessTier.CRITICAL

        # Eligibility flags
        is_news_eligible = bool(fresh_score >= 60.0 and eeat_score >= 60.0 and headline_score >= 60.0)
        is_discover_eligible = bool(discover_audit.is_eligible and headline_score >= 70.0 and eeat_score >= 60.0)

        # Prioritized recommendations
        prioritized_recs: List[str] = []
        if not discover_audit.is_eligible:
            prioritized_recs.extend(discover_audit.recommendations)
        if headline_audit.score < 80.0:
            prioritized_recs.extend(headline_audit.suggestions)
        if fresh_score < 75.0:
            prioritized_recs.extend(fresh_warn)
        if eeat_score < 75.0:
            prioritized_recs.extend(eeat_warn)
        if paywall_score < 80.0:
            prioritized_recs.extend(paywall_warn)

        return NewsSEOAuditResponse(
            composite_score=composite,
            readiness_tier=tier,
            freshness_factor=fresh_score,
            discover_factor=discover_score,
            eeat_factor=eeat_score,
            schema_paywall_factor=paywall_score,
            headline_factor=headline_score,
            is_google_news_eligible=is_news_eligible,
            is_discover_eligible=is_discover_eligible,
            headline_audit=headline_audit,
            discover_audit=discover_audit,
            prioritized_recommendations=prioritized_recs,
        )

    def generate_news_schema(self, request: NewsSchemaGenerateRequest) -> NewsSchemaGenerateResponse:
        """
        Synthesize valid Schema.org NewsArticle (or specialized subtype) JSON-LD.
        """
        warnings: List[str] = []

        # Normalize dates
        date_pub = request.date_published
        date_mod = request.date_modified or request.date_published

        # Determine type
        schema_type = request.article_type.value if hasattr(request.article_type, "value") else str(request.article_type)

        schema: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": schema_type,
            "mainEntityOfPage": {
                "@type": "WebPage",
                "@id": request.canonical_url,
            },
            "headline": request.headline,
            "description": request.description,
            "datePublished": date_pub,
            "dateModified": date_mod,
        }

        # Images
        if request.image_urls:
            schema["image"] = request.image_urls
        else:
            warnings.append("No image_urls provided; Google News and Discover require lead images.")

        # Dateline
        if request.dateline:
            schema["dateline"] = request.dateline

        # Author entity
        if request.author:
            author_node: Dict[str, Any] = {
                "@type": "Person",
                "name": request.author.name,
            }
            if request.author.job_title:
                author_node["jobTitle"] = request.author.job_title
            if request.author.bio:
                author_node["description"] = request.author.bio
            if request.author.same_as:
                author_node["sameAs"] = request.author.same_as
            if request.author.email:
                author_node["email"] = request.author.email
            schema["author"] = [author_node]
        else:
            warnings.append("Missing author; NewsArticle requires author Person markup.")

        # Publisher entity
        if request.publisher:
            pub_node: Dict[str, Any] = {
                "@type": "NewsMediaOrganization",
                "name": request.publisher.name,
                "url": request.publisher.url,
            }
            if request.publisher.logo_url:
                pub_node["logo"] = {
                    "@type": "ImageObject",
                    "url": request.publisher.logo_url,
                }
            if request.publisher.masthead_url:
                pub_node["masthead"] = request.publisher.masthead_url
            if request.publisher.corrections_policy_url:
                pub_node["correctionsPolicy"] = request.publisher.corrections_policy_url
            if request.publisher.ethics_policy_url:
                pub_node["ethicsPolicy"] = request.publisher.ethics_policy_url
            if request.publisher.diversity_policy_url:
                pub_node["diversityPolicy"] = request.publisher.diversity_policy_url
            if request.publisher.fact_checking_policy_url:
                pub_node["verificationFactCheckingPolicy"] = request.publisher.fact_checking_policy_url
            schema["publisher"] = pub_node
        else:
            warnings.append("Missing publisher; Google Rich Results require publisher markup.")

        # Paywall configuration
        if request.paywall_config and not request.paywall_config.is_accessible_for_free:
            schema["isAccessibleForFree"] = False
            schema["hasPart"] = {
                "@type": "WebPageElement",
                "isAccessibleForFree": False,
                "cssSelector": request.paywall_config.css_selector,
            }
        else:
            schema["isAccessibleForFree"] = True

        # Formatting
        json_str = json.dumps(schema, indent=2, ensure_ascii=False)
        if request.include_script_tag:
            formatted = f'<script type="application/ld+json">\n{json_str}\n</script>'
        else:
            formatted = json_str

        return NewsSchemaGenerateResponse(
            schema_payload=schema,
            formatted_snippet=formatted,
            validation_warnings=warnings,
        )

    def generate_liveblog_schema(self, request: LiveBlogGenerateRequest) -> LiveBlogGenerateResponse:
        """
        Synthesize Schema.org LiveBlogPosting JSON-LD for real-time coverage.
        """
        warnings: List[str] = []

        schema: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "LiveBlogPosting",
            "@id": request.canonical_url,
            "headline": request.headline,
            "description": request.description,
            "coverageStartTime": request.coverage_start_time,
            "mainEntityOfPage": {
                "@type": "WebPage",
                "@id": request.canonical_url,
            },
        }

        if request.coverage_end_time:
            schema["coverageEndTime"] = request.coverage_end_time

        # Publisher
        if request.publisher:
            pub_node: Dict[str, Any] = {
                "@type": "NewsMediaOrganization",
                "name": request.publisher.name,
                "url": request.publisher.url,
            }
            if request.publisher.logo_url:
                pub_node["logo"] = {
                    "@type": "ImageObject",
                    "url": request.publisher.logo_url,
                }
            schema["publisher"] = pub_node

        # Author
        if request.author:
            schema["author"] = {
                "@type": "Person",
                "name": request.author.name,
            }

        # Updates
        live_updates: List[Dict[str, Any]] = []
        for upd in request.updates:
            u_node: Dict[str, Any] = {
                "@type": "BlogPosting",
                "headline": upd.headline,
                "articleBody": upd.article_body,
                "datePublished": upd.date_published,
                "dateModified": upd.date_modified or upd.date_published,
            }
            if upd.update_url:
                u_node["url"] = upd.update_url
            else:
                u_node["url"] = f"{request.canonical_url}#{upd.update_id}"

            if upd.author_name:
                u_node["author"] = {
                    "@type": "Person",
                    "name": upd.author_name,
                }
            live_updates.append(u_node)

        schema["liveBlogUpdate"] = live_updates

        if not live_updates:
            warnings.append("LiveBlogPosting has 0 updates; Google requires at least 1 update to render in Search.")

        json_str = json.dumps(schema, indent=2, ensure_ascii=False)
        if request.include_script_tag:
            formatted = f'<script type="application/ld+json">\n{json_str}\n</script>'
        else:
            formatted = json_str

        return LiveBlogGenerateResponse(
            schema_payload=schema,
            formatted_snippet=formatted,
            update_count=len(live_updates),
            validation_warnings=warnings,
        )

    def get_standards_catalog(self) -> NewsStandardsResponse:
        """
        Return authoritative Google News, Discover, and Publisher Center standards.
        """
        return NewsStandardsResponse(
            google_news_spec={
                "inclusion_criteria": "Algorithmic inclusion via Google Search systems; Google Publisher Center is optional for branding.",
                "freshness_policy": "Articles must have clear, transparent publication and modification dates. Top stories typically reflect news published within 48 hours.",
                "transparency_requirements": "Named bylines, author biographies, publisher contact information, corrections policies, and ownership disclosures.",
                "dateline_policy": "Datelines should accurately represent the geographic location from where the reporting originated.",
            },
            google_discover_spec={
                "minimum_image_width_px": 1200,
                "aspect_ratio_recommendations": ["16:9", "4:3", "1:1"],
                "required_robots_meta": "max-image-preview:large",
                "content_guidelines": "Factual headlines without curiosity gaps or exaggerated emotional clickbait. Avoid click-to-reveal mechanisms.",
            },
            paywall_flexible_sampling_spec={
                "schema_type": "NewsArticle or Article",
                "property": "isAccessibleForFree: False",
                "part_markup": "hasPart: WebPageElement with isAccessibleForFree: False and explicit cssSelector",
                "cloaking_rules": "Paywalled content must be accessible to Googlebot; Google verifies content parity to prevent cloaking violations.",
            },
            live_blog_spec={
                "schema_type": "LiveBlogPosting",
                "required_properties": ["headline", "coverageStartTime", "liveBlogUpdate"],
                "update_schema": "BlogPosting with headline, articleBody, datePublished, and url anchor",
                "lifecycle": "Add coverageEndTime when the live coverage concludes.",
            },
        )
