"""Robots Exclusion Protocol (REP), X-Robots-Tag & Directive Conflict Resolution Engine (TASK-095)."""

import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    RepAuditRequest,
    RepAuditResult,
    RepBatchAuditRequest,
    RepBatchAuditResponse,
    RepConflictType,
    RepRuleFormat,
    RepRuleGenerateRequest,
    RepRuleGenerateResponse,
    RepStandardsCatalogResponse,
    RobotsDirectiveSet,
)

logger = logging.getLogger(__name__)


class RepEngine:
    """Enterprise engine for analyzing Robots Exclusion Protocol (REP) directives, headers, and conflicts."""

    STANDARD_DIRECTIVES: Dict[str, str] = {
        "index": "Allows search engine crawlers to index the document and present it in search results.",
        "noindex": "Instructs search engines not to index the document or display it in search results.",
        "follow": "Instructs crawlers to follow outbound hyperlinks found on the document.",
        "nofollow": "Instructs crawlers not to follow or pass PageRank equity across outbound hyperlinks.",
        "all": "Equivalent to 'index, follow'. The default baseline assumption for uncapped pages.",
        "none": "Equivalent to 'noindex, nofollow'. Completely drops document from index and outbound crawling.",
    }

    EXTENDED_GOOGLE_DIRECTIVES: Dict[str, str] = {
        "max-snippet:[number]": "Limits search result text snippet to specified characters (-1: unlimited, 0: no snippet).",
        "max-image-preview:[none|standard|large]": "Mandatory for Google Discover cards. 'large' allows high-resolution card view.",
        "max-video-preview:[number]": "Limits video animated preview snippet to [number] seconds (-1: unlimited).",
        "noarchive": "Prevents search engines from caching and displaying a 'Cached' snapshot link.",
        "nosnippet": "Suppresses all text snippets and video previews in search results.",
        "noimageindex": "Prevents images on the page from appearing in Google Images search results.",
        "notranslate": "Prevents Google from offering algorithmic translation of the page in SERP.",
        "unavailable_after:[RFC-850]": "Explicitly schedule automatic page de-indexation after specified date/time.",
    }

    COMMON_TRAPS_AND_PITFALLS: Dict[str, str] = {
        "Disallowed but Noindexed": "If a page is blocked via robots.txt Disallow, Googlebot CANNOT crawl it to read the 'noindex' tag. It may remain indexed without content.",
        "Sitemap with Noindex": "Submitting a noindexed URL in sitemap.xml sends contradictory indexing signals to Google Search Console.",
        "Header vs HTML Conflict": "X-Robots-Tag HTTP headers are evaluated alongside HTML meta tags; most restrictive directive always wins.",
        "Accidental Nosnippet": "Applying 'nosnippet' or 'max-snippet:0' strips rich meta descriptions, severely depressing CTR.",
        "Missing Discover Flag": "Editorial pages lacking 'max-image-preview:large' are disqualified from high-traffic Google Discover carousels.",
    }

    PRECEDENCE_RULES: Dict[str, str] = {
        "Most Restrictive Wins": "When contradictory directives occur (e.g. index vs noindex), search engines strictly honor the more restrictive directive (noindex).",
        "Bot Specificity Overrides Global": "<meta name='googlebot'> takes precedence over <meta name='robots'> for Google crawlers.",
        "Header Equal Priority": "HTTP X-Robots-Tag headers carry equal legal weight to HTML meta tags, but take precedence if HTML parsing is skipped (PDFs, non-HTML).",
        "Crawl Blocking vs Indexing": "Robots.txt governs crawling access; Meta robots governs search indexation. Blocking crawl does NOT remove existing indexation.",
    }

    @classmethod
    def parse_directive_string(cls, content: Optional[str]) -> Tuple[RobotsDirectiveSet, List[str]]:
        """Parse raw directive string into structured RobotsDirectiveSet and return syntax warnings."""
        if not content:
            return RobotsDirectiveSet(raw_content=""), []

        cleaned = content.strip()
        tokens = [t.strip().lower() for t in cleaned.split(",") if t.strip()]
        warnings: List[str] = []

        index_val: Optional[bool] = None
        follow_val: Optional[bool] = None
        noarchive = False
        nosnippet = False
        noimageindex = False
        notranslate = False
        max_snippet: Optional[int] = None
        max_image_preview: Optional[str] = None
        max_video_preview: Optional[int] = None
        unavailable_after: Optional[str] = None

        seen_directives: Set[str] = set()

        for token in tokens:
            # Check for key:value format
            if ":" in token:
                key, val = token.split(":", 1)
                key = key.strip()
                val = val.strip()

                if key == "max-snippet":
                    try:
                        max_snippet = int(val)
                    except ValueError:
                        warnings.append(f"Invalid integer value for max-snippet: '{val}'")
                elif key == "max-image-preview":
                    if val in ["none", "standard", "large"]:
                        max_image_preview = val
                    else:
                        warnings.append(f"Invalid value for max-image-preview: '{val}'. Expected none, standard, or large.")
                elif key == "max-video-preview":
                    try:
                        max_video_preview = int(val)
                    except ValueError:
                        warnings.append(f"Invalid integer value for max-video-preview: '{val}'")
                elif key == "unavailable_after":
                    unavailable_after = val
                else:
                    warnings.append(f"Unrecognized parameterized directive: '{token}'")
                continue

            # Standard keyword directives
            if token == "all":
                index_val = True
                follow_val = True
            elif token == "none":
                index_val = False
                follow_val = False
            elif token == "index":
                if index_val is False:
                    warnings.append("Contradictory directives: both 'index' and 'noindex' specified.")
                index_val = True
            elif token == "noindex":
                if index_val is True:
                    warnings.append("Contradictory directives: both 'index' and 'noindex' specified.")
                index_val = False
            elif token == "follow":
                if follow_val is False:
                    warnings.append("Contradictory directives: both 'follow' and 'nofollow' specified.")
                follow_val = True
            elif token == "nofollow":
                if follow_val is True:
                    warnings.append("Contradictory directives: both 'follow' and 'nofollow' specified.")
                follow_val = False
            elif token == "noarchive":
                noarchive = True
            elif token == "nosnippet":
                nosnippet = True
            elif token == "noimageindex":
                noimageindex = True
            elif token == "notranslate":
                notranslate = True
            else:
                warnings.append(f"Unrecognized robots directive token: '{token}'")

        return RobotsDirectiveSet(
            raw_content=cleaned,
            index=index_val,
            follow=follow_val,
            noarchive=noarchive,
            nosnippet=nosnippet,
            noimageindex=noimageindex,
            notranslate=notranslate,
            max_snippet=max_snippet,
            max_image_preview=max_image_preview,
            max_video_preview=max_video_preview,
            unavailable_after=unavailable_after,
        ), warnings

    @classmethod
    def audit_url(cls, request: RepAuditRequest) -> RepAuditResult:
        """Audit single page across HTTP headers, HTML tags, robots.txt disallow, and XML sitemaps."""
        conflicts: List[RepConflictType] = []
        details: List[str] = []
        recommendations: List[str] = []

        # 1. Parse all inputs
        parsed_html_robots, html_warnings = cls.parse_directive_string(request.html_meta_robots)
        parsed_html_googlebot, gbot_warnings = cls.parse_directive_string(request.html_meta_googlebot)

        header_strings = request.x_robots_tag_headers or []
        combined_header_str = ", ".join(header_strings) if header_strings else None
        parsed_headers, header_warnings = cls.parse_directive_string(combined_header_str)

        all_warnings = html_warnings + gbot_warnings + header_warnings
        if any("Contradictory directives" in w for w in all_warnings):
            conflicts.append(RepConflictType.CONTRADICTORY_DIRECTIVES)
            for w in all_warnings:
                if "Contradictory" in w:
                    details.append(f"Contradiction in directives: {w}")

        if any("Unrecognized" in w or "Invalid" in w for w in all_warnings):
            conflicts.append(RepConflictType.MALFORMED_DIRECTIVE)
            for w in all_warnings:
                if "Unrecognized" in w or "Invalid" in w:
                    details.append(f"Syntax anomaly: {w}")

        # 2. Multi-source conflict: Header vs HTML
        if request.x_robots_tag_headers and request.html_meta_robots:
            # Check index divergence
            if parsed_headers.index is not None and parsed_html_robots.index is not None:
                if parsed_headers.index != parsed_html_robots.index:
                    conflicts.append(RepConflictType.HEADER_HTML_CONFLICT)
                    details.append(
                        f"Header vs HTML mismatch: HTTP X-Robots-Tag specifies index={parsed_headers.index}, "
                        f"while HTML <meta name='robots'> specifies index={parsed_html_robots.index}. "
                        "Search engines strictly prioritize the more restrictive directive."
                    )
            # Check follow divergence
            if parsed_headers.follow is not None and parsed_html_robots.follow is not None:
                if parsed_headers.follow != parsed_html_robots.follow:
                    if RepConflictType.HEADER_HTML_CONFLICT not in conflicts:
                        conflicts.append(RepConflictType.HEADER_HTML_CONFLICT)
                    details.append(
                        f"Header vs HTML mismatch: HTTP X-Robots-Tag specifies follow={parsed_headers.follow}, "
                        f"while HTML meta specifies follow={parsed_html_robots.follow}."
                    )

        # 3. User-Agent specific conflict: googlebot vs robots
        if request.html_meta_googlebot and request.html_meta_robots:
            if (
                parsed_html_googlebot.index is not None
                and parsed_html_robots.index is not None
                and parsed_html_googlebot.index != parsed_html_robots.index
            ):
                conflicts.append(RepConflictType.USER_AGENT_CONFLICT)
                details.append(
                    f"User-agent override: <meta name='googlebot'> specifies index={parsed_html_googlebot.index}, "
                    f"overriding generic <meta name='robots'> index={parsed_html_robots.index} for Googlebot."
                )

        # 4. Resolve Effective Directives (Precedence: Restrictive wins; Googlebot overrides generic for Google)
        # Default is indexable and followable if unspecified
        eff_index = True
        eff_follow = True

        # If any source says noindex, noindex wins!
        if (
            parsed_headers.index is False
            or parsed_html_googlebot.index is False
            or parsed_html_robots.index is False
        ):
            eff_index = False
        elif (
            parsed_headers.index is True
            or parsed_html_googlebot.index is True
            or parsed_html_robots.index is True
        ):
            eff_index = True

        # If any source says nofollow, nofollow wins!
        if (
            parsed_headers.follow is False
            or parsed_html_googlebot.follow is False
            or parsed_html_robots.follow is False
        ):
            eff_follow = False
        elif (
            parsed_headers.follow is True
            or parsed_html_googlebot.follow is True
            or parsed_html_robots.follow is True
        ):
            eff_follow = True

        # Aggregate boolean flags
        noarchive = parsed_headers.noarchive or parsed_html_googlebot.noarchive or parsed_html_robots.noarchive
        nosnippet = parsed_headers.nosnippet or parsed_html_googlebot.nosnippet or parsed_html_robots.nosnippet
        noimageindex = (
            parsed_headers.noimageindex
            or parsed_html_googlebot.noimageindex
            or parsed_html_robots.noimageindex
        )
        notranslate = parsed_headers.notranslate or parsed_html_googlebot.notranslate or parsed_html_robots.notranslate

        # Parameterized values (take most restrictive or specified)
        max_snip = None
        for s in [parsed_headers.max_snippet, parsed_html_googlebot.max_snippet, parsed_html_robots.max_snippet]:
            if s is not None:
                max_snip = s if max_snip is None else min(max_snip, s)

        max_img = None
        for img in [parsed_headers.max_image_preview, parsed_html_googlebot.max_image_preview, parsed_html_robots.max_image_preview]:
            if img is not None:
                max_img = img

        max_vid = None
        for vid in [parsed_headers.max_video_preview, parsed_html_googlebot.max_video_preview, parsed_html_robots.max_video_preview]:
            if vid is not None:
                max_vid = vid if max_vid is None else min(max_vid, vid)

        # 5. Check Robots.txt Disallow + Noindex Trap
        if request.is_disallowed_in_robots_txt and not eff_index:
            conflicts.append(RepConflictType.DISALLOWED_AND_NOINDEX)
            details.append(
                "CRITICAL TRAP: URL is blocked via robots.txt Disallow while specifying 'noindex'. "
                "Googlebot cannot crawl the document to see the 'noindex' directive, so if inbound links exist, "
                "the URL will remain indexed in search results as an empty snippet."
            )
            recommendations.append(
                "Remove robots.txt Disallow rule to permit Googlebot to crawl and process the 'noindex' directive."
            )

        # 6. Check Sitemap + Noindex Trap
        if request.is_in_sitemap and not eff_index:
            conflicts.append(RepConflictType.SITEMAP_WITH_NOINDEX)
            details.append(
                "Sitemap Inconsistency: URL is present in XML sitemap but resolves to 'noindex'. "
                "Sitemaps must exclusively contain 200 OK indexable canonical URLs."
            )
            recommendations.append(
                "Remove this noindexed URL from the XML sitemap or update robots directives to 'index'."
            )

        # 7. Check Discover eligibility
        is_discover_eligible = eff_index and max_img == "large"
        if eff_index and max_img != "large":
            conflicts.append(RepConflictType.DISCOVER_INELIGIBLE)
            details.append(
                "Google Discover Ineligibility: Missing 'max-image-preview:large'. "
                "Google Discover requires this directive to display large image cards, capturing maximal CTR."
            )
            recommendations.append(
                "Add 'max-image-preview:large' to enable rich Google Discover presentation."
            )

        # 8. Check Snippet suppression
        is_snippet_allowed = eff_index and not nosnippet and max_snip != 0
        if eff_index and (nosnippet or max_snip == 0):
            conflicts.append(RepConflictType.SNIPPET_SUPPRESSION)
            details.append(
                "SERP CTR Penalty: Text snippets are completely suppressed via 'nosnippet' or 'max-snippet:0'."
            )
            recommendations.append(
                "Remove 'nosnippet' or set 'max-snippet:-1' to restore informative search snippet previews."
            )

        # 9. Compute REP Health Score (0-100)
        score = 100.0
        if RepConflictType.DISALLOWED_AND_NOINDEX in conflicts:
            score -= 40.0
        if RepConflictType.SITEMAP_WITH_NOINDEX in conflicts:
            score -= 25.0
        if RepConflictType.HEADER_HTML_CONFLICT in conflicts:
            score -= 20.0
        if RepConflictType.CONTRADICTORY_DIRECTIVES in conflicts:
            score -= 20.0
        if RepConflictType.USER_AGENT_CONFLICT in conflicts:
            score -= 15.0
        if RepConflictType.SNIPPET_SUPPRESSION in conflicts:
            score -= 15.0
        if RepConflictType.DISCOVER_INELIGIBLE in conflicts:
            score -= 10.0
        if RepConflictType.MALFORMED_DIRECTIVE in conflicts:
            score -= 10.0

        rep_health_score = round(max(0.0, min(100.0, score)), 1)

        # Construct recommended HTML and HTTP tags
        rec_tokens = []
        rec_tokens.append("index" if eff_index else "noindex")
        rec_tokens.append("follow" if eff_follow else "nofollow")
        if eff_index:
            rec_tokens.append("max-image-preview:large")
            rec_tokens.append("max-snippet:-1")
            rec_tokens.append("max-video-preview:-1")
        if noarchive:
            rec_tokens.append("noarchive")

        rec_content = ", ".join(rec_tokens)
        rec_html = f'<meta name="robots" content="{rec_content}">'
        rec_header = f"X-Robots-Tag: {rec_content}"

        if not recommendations:
            recommendations.append("All robots directives, headers, and protocol rules are harmonious and fully optimized.")

        effective_dict = {
            "index": eff_index,
            "follow": eff_follow,
            "noarchive": noarchive,
            "nosnippet": nosnippet,
            "noimageindex": noimageindex,
            "notranslate": notranslate,
            "max_snippet": max_snip,
            "max_image_preview": max_img,
            "max_video_preview": max_vid,
            "unavailable_after": parsed_headers.unavailable_after or parsed_html_robots.unavailable_after,
        }

        return RepAuditResult(
            url=request.url,
            is_indexable=eff_index,
            is_followable=eff_follow,
            is_discover_eligible=is_discover_eligible,
            is_snippet_allowed=is_snippet_allowed,
            effective_directives=effective_dict,
            conflicts_detected=conflicts,
            conflict_details=details,
            rep_health_score=rep_health_score,
            recommended_html_tag=rec_html,
            recommended_http_header=rec_header,
            recommendations=recommendations,
        )

    @classmethod
    def audit_batch(cls, request: RepBatchAuditRequest) -> RepBatchAuditResponse:
        """Audit collection of URLs, synthesizing macro health and systemic recommendations."""
        pages = request.pages or []
        if not pages:
            return RepBatchAuditResponse(
                total_pages=0,
                indexable_count=0,
                noindex_count=0,
                conflict_count=0,
                discover_ready_count=0,
                overall_health_score=100.0,
                results=[],
                systemic_recommendations=["No pages provided for REP batch audit."],
            )

        results: List[RepAuditResult] = []
        indexable_count = 0
        noindex_count = 0
        conflict_count = 0
        discover_ready_count = 0
        total_score = 0.0

        disallow_noindex_sum = 0
        sitemap_noindex_sum = 0
        header_conflict_sum = 0
        discover_missing_sum = 0

        for page in pages:
            res = cls.audit_url(page)
            results.append(res)
            total_score += res.rep_health_score

            if res.is_indexable:
                indexable_count += 1
            else:
                noindex_count += 1

            if res.conflicts_detected:
                conflict_count += 1

            if res.is_discover_eligible:
                discover_ready_count += 1

            if RepConflictType.DISALLOWED_AND_NOINDEX in res.conflicts_detected:
                disallow_noindex_sum += 1
            if RepConflictType.SITEMAP_WITH_NOINDEX in res.conflicts_detected:
                sitemap_noindex_sum += 1
            if RepConflictType.HEADER_HTML_CONFLICT in res.conflicts_detected:
                header_conflict_sum += 1
            if RepConflictType.DISCOVER_INELIGIBLE in res.conflicts_detected:
                discover_missing_sum += 1

        total_pages = len(pages)
        overall_health = round(total_score / total_pages, 1)

        sys_recs: List[str] = []
        if disallow_noindex_sum > 0:
            sys_recs.append(
                f"URGENT: {disallow_noindex_sum} URL(s) are trapped in robots.txt Disallow while marked with noindex. Unblock crawling to purge from index."
            )
        if sitemap_noindex_sum > 0:
            sys_recs.append(
                f"HIGH: {sitemap_noindex_sum} noindexed URL(s) detected in XML sitemaps. Purge non-indexable URLs from sitemap index."
            )
        if header_conflict_sum > 0:
            sys_recs.append(
                f"MEDIUM: {header_conflict_sum} URL(s) exhibit contradictory HTTP X-Robots-Tag vs HTML meta directives. Standardize server response headers."
            )
        if discover_missing_sum > 0:
            sys_recs.append(
                f"OPPORTUNITY: {discover_missing_sum} indexable URL(s) lack 'max-image-preview:large'. Add directive to capture Google Discover traffic."
            )
        if not sys_recs:
            sys_recs.append("All audited URLs possess synchronized, conflict-free robots directives and Discover readiness.")

        return RepBatchAuditResponse(
            total_pages=total_pages,
            indexable_count=indexable_count,
            noindex_count=noindex_count,
            conflict_count=conflict_count,
            discover_ready_count=discover_ready_count,
            overall_health_score=overall_health,
            results=results,
            systemic_recommendations=sys_recs,
        )

    @classmethod
    def generate_rule(cls, request: RepRuleGenerateRequest) -> RepRuleGenerateResponse:
        """Generate standardized robots directive code across HTML, Nginx, Apache, or Next.js."""
        tokens: List[str] = []
        tokens.append("index" if request.index else "noindex")
        tokens.append("follow" if request.follow else "nofollow")

        if request.index:
            if request.enable_discover:
                tokens.append("max-image-preview:large")
            if request.allow_snippets:
                tokens.append(f"max-snippet:{request.max_snippet}")
                tokens.append(f"max-video-preview:{request.max_video_preview}")
            else:
                tokens.append("nosnippet")
        else:
            tokens.append("noarchive")

        if request.noarchive and "noarchive" not in tokens:
            tokens.append("noarchive")

        directive_str = ", ".join(tokens)
        fmt = request.format

        if fmt == RepRuleFormat.HTML:
            code = f'<meta name="robots" content="{directive_str}">'
        elif fmt == RepRuleFormat.NGINX:
            code = f'add_header X-Robots-Tag "{directive_str}" always;'
        elif fmt == RepRuleFormat.APACHE:
            code = f'Header set X-Robots-Tag "{directive_str}"'
        elif fmt == RepRuleFormat.NEXTJS:
            metadata_dict = {
                "robots": {
                    "index": request.index,
                    "follow": request.follow,
                    "nocache": request.noarchive,
                    "googleBot": {
                        "index": request.index,
                        "follow": request.follow,
                        "max-video-preview": request.max_video_preview if request.index else -1,
                        "max-image-preview": "large" if (request.index and request.enable_discover) else "none",
                        "max-snippet": request.max_snippet if (request.index and request.allow_snippets) else 0,
                    },
                }
            }
            code = f"// Next.js App Router metadata configuration\nexport const metadata = {json.dumps(metadata_dict, indent=2)};"
        else:
            raise ValueError(f"Unsupported format: {fmt}")

        summary = {
            "index": request.index,
            "follow": request.follow,
            "enable_discover": request.enable_discover,
            "allow_snippets": request.allow_snippets,
            "directive_string": directive_str,
        }

        return RepRuleGenerateResponse(
            format=fmt,
            code_snippet=code,
            directive_summary=summary,
        )

    @classmethod
    def get_standards_catalog(cls) -> RepStandardsCatalogResponse:
        """Retrieve authoritative guide on Robots Exclusion Protocol standards and precedence rules."""
        return RepStandardsCatalogResponse(
            standard_directives=cls.STANDARD_DIRECTIVES,
            extended_google_directives=cls.EXTENDED_GOOGLE_DIRECTIVES,
            common_traps_and_pitfalls=cls.COMMON_TRAPS_AND_PITFALLS,
            precedence_rules=cls.PRECEDENCE_RULES,
        )
