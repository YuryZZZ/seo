"""Faceted Navigation, Query Parameter Canonicalization & Crawl Budget Engine.

Enforces Google, Bing, and RFC standards for:
- Query parameter categorization (tracking, session, sorting, pagination, facets).
- Passive and tracking parameter stripping (UTMs, click IDs, affiliate tags).
- Deterministic canonical URL generation (scheme/host normalization, default port removal,
  fragment stripping, alphabetical parameter sorting, empty/default value pruning).
- Self-referencing vs alternate canonical targeting.
- Combinatorial faceted navigation crawl trap prevention (multi-filter noindexing).
- Batch cluster auditing, crawl budget waste ratio computation, and robots.txt rule generation.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Dict, List, Optional, Set, Tuple, Any
from datetime import datetime, timezone

from src.api.schemas import (
    ParamCategory,
    ParamAction,
    ParamClassification,
    UrlCanonicalizeRequest,
    UrlCanonicalizeResponse,
    DuplicateCanonicalGroup,
    FacetedClusterAnalysisRequest,
    FacetedClusterAnalysisResponse,
    CanonicalPolicyCatalogResponse,
)


class CanonicalEngine:
    """Enterprise engine for URL normalization, query parameter policies,

    and faceted navigation crawl budget optimization.
    """

    # Tracking, campaign, and attribution query parameters (always strip from canonicals)
    TRACKING_PARAMS: Set[str] = {
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
        "utm_id", "utm_source_platform", "utm_creative_format", "utm_marketing_tactic",
        "gclid", "gclsrc", "dclid", "wbraid", "gbraid",
        "fbclid",
        "msclkid",
        "mc_eid", "mc_cid",
        "_hsenc", "_hsmi",
        "ref", "ref_src", "ref_url", "source",
        "affiliate_id", "aff_id", "aff_sub",
        "spm", "igshid", "yclid", "zanpid",
        "trk", "tracking_id", "_ga", "_gl",
    }

    # Session state query parameters (strip or canonicalize to cookieless base)
    SESSION_PARAMS: Set[str] = {
        "session_id", "sessionid", "sid", "phpsessid", "jsessionid",
        "aspsessionid", "s_id", "cfid", "cftoken",
    }

    # Reordering, sorting, and display direction parameters
    SORTING_PARAMS: Set[str] = {
        "sort", "order", "orderby", "dir", "sort_by", "sort_order", "sortorder", "direction",
    }

    # Pagination parameters
    PAGINATION_PARAMS: Set[str] = {
        "page", "p", "pg", "page_number", "pagenumber", "offset", "start",
    }

    # Default baseline parameter values (pruned when matching defaults)
    DEFAULT_PARAM_VALUES: Dict[str, Set[str]] = {
        "page": {"1", "0"},
        "p": {"1", "0"},
        "pg": {"1", "0"},
        "sort": {"default", "relevance", "none"},
        "order": {"asc", "default"},
        "dir": {"asc"},
    }

    @classmethod
    def classify_parameter(
        cls,
        param: str,
        value: str,
        allowed_facets: Optional[Set[str]] = None,
    ) -> ParamClassification:
        """Classifies a single query parameter and assigns canonical action & reason."""
        lowered = param.lower().strip()
        val_clean = value.strip()

        # 1. Tracking
        if lowered in cls.TRACKING_PARAMS or lowered.startswith("utm_") or lowered.startswith("ga_"):
            return ParamClassification(
                param=param,
                value=val_clean,
                category=ParamCategory.TRACKING,
                action=ParamAction.STRIP,
                reason="Marketing/attribution tracking parameter must be stripped to prevent duplicate indexing."
            )

        # 2. Session IDs
        if lowered in cls.SESSION_PARAMS:
            return ParamClassification(
                param=param,
                value=val_clean,
                category=ParamCategory.SESSION,
                action=ParamAction.STRIP,
                reason="Session state identifier causes infinite URL duplication and crawl traps."
            )

        # 3. Sorting
        if lowered in cls.SORTING_PARAMS:
            return ParamClassification(
                param=param,
                value=val_clean,
                category=ParamCategory.SORTING,
                action=ParamAction.CANONICALIZE_TO_BASE,
                reason="Reordering/sorting parameters display duplicate content and should canonicalize to base unsorted view."
            )

        # 4. Pagination
        if lowered in cls.PAGINATION_PARAMS:
            if val_clean in {"1", "0", ""}:
                return ParamClassification(
                    param=param,
                    value=val_clean,
                    category=ParamCategory.PAGINATION,
                    action=ParamAction.STRIP,
                    reason="Default page 1 should be stripped to avoid duplicate content against base listing."
                )
            return ParamClassification(
                param=param,
                value=val_clean,
                category=ParamCategory.PAGINATION,
                action=ParamAction.PRESERVE,
                reason="Subsequent paginated pages (page > 1) must self-canonicalize and be indexed per Google standards."
            )

        # 5. Faceted filter vs Unknown
        if allowed_facets and lowered in allowed_facets:
            return ParamClassification(
                param=param,
                value=val_clean,
                category=ParamCategory.FILTER,
                action=ParamAction.PRESERVE,
                reason="Explicitly allowed indexable faceted navigation filter."
            )

        # Common facet naming conventions (e.g. color, size, brand, category, tag, type, price)
        if any(f in lowered for f in ["color", "size", "brand", "cat", "price", "filter", "tag", "type", "material", "rating", "author"]):
            return ParamClassification(
                param=param,
                value=val_clean,
                category=ParamCategory.FILTER,
                action=ParamAction.PRESERVE,
                reason="Faceted filter parameter detected."
            )

        return ParamClassification(
            param=param,
            value=val_clean,
            category=ParamCategory.UNKNOWN,
            action=ParamAction.PRESERVE,
            reason="Unrecognized query parameter preserved in canonical representation."
        )

    @staticmethod
    def _has_control_chars(value: str) -> bool:
        return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)

    @classmethod
    def _split_url_checked(cls, raw_url: str) -> urllib.parse.SplitResult:
        """Safely split a URL, rejecting control chars, malformed IPv6, and out-of-range ports."""
        if cls._has_control_chars(raw_url):
            raise ValueError("Input URL must not contain control characters.")
        try:
            parsed = urllib.parse.urlsplit(raw_url)
            _ = parsed.port
        except ValueError as exc:
            raise ValueError(f"Malformed URL '{raw_url}': {exc}") from exc
        return parsed

    @classmethod
    def normalize_url(cls, raw_url: str) -> str:
        """Sanitizes scheme, host, default ports, and trailing fragments."""
        if not raw_url or not isinstance(raw_url, str):
            return ""

        url = raw_url.strip()
        if not url:
            return ""
        # Prepend https:// if protocol-relative
        if url.startswith("//"):
            url = "https:" + url

        parsed = cls._split_url_checked(url)
        scheme = parsed.scheme.lower() if parsed.scheme else "https"
        netloc = parsed.netloc.lower()

        # Remove default ports
        if ":" in netloc:
            host_parts = netloc.split(":")
            if len(host_parts) == 2:
                host, port = host_parts[0], host_parts[1]
                if (scheme == "http" and port == "80") or (scheme == "https" and port == "443"):
                    netloc = host

        path = parsed.path if parsed.path else "/"

        # Drop fragment
        reconstructed = urllib.parse.urlunsplit((scheme, netloc, path, parsed.query, ""))
        return reconstructed

    @classmethod
    def canonicalize_url(
        cls,
        raw_url: str,
        allowed_indexable_facets: Optional[List[str]] = None,
        max_indexable_facets: int = 1,
        default_param_values: Optional[Dict[str, str]] = None,
    ) -> UrlCanonicalizeResponse:
        """Executes full query parameter canonicalization, facet policy enforcement,

        and HTML/HTTP directive generation.
        """
        if not isinstance(raw_url, str) or not raw_url.strip():
            raise ValueError("Input URL cannot be empty.")

        normalized_orig = cls.normalize_url(raw_url)
        parsed = cls._split_url_checked(normalized_orig)

        scheme = parsed.scheme
        netloc = parsed.netloc
        path = parsed.path

        # Parse query params (preserving order for analysis)
        raw_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)

        allowed_facets_set = {f.lower().strip() for f in allowed_indexable_facets} if allowed_indexable_facets else None

        defaults: Dict[str, Set[str]] = dict(cls.DEFAULT_PARAM_VALUES)
        if default_param_values:
            for k, v in default_param_values.items():
                k_low = k.lower().strip()
                if k_low not in defaults:
                    defaults[k_low] = set()
                defaults[k_low].add(str(v).lower().strip())

        classified: List[ParamClassification] = []
        stripped_keys: List[str] = []
        preserved_params: List[Tuple[str, str]] = []
        remediation_notes: List[str] = []

        active_facets: List[Tuple[str, str]] = []
        has_sorting = False
        has_session = False
        is_indexable = True
        robots_directive = "index, follow"

        for k, v in raw_pairs:
            k_clean = k.strip()
            v_clean = v.strip()
            k_low = k_clean.lower()
            v_low = v_clean.lower()

            # Check if empty value
            if not v_clean:
                stripped_keys.append(k_clean)
                remediation_notes.append(f"Pruned empty query parameter: '{k_clean}'")
                continue

            # Check if default value
            if k_low in defaults and v_low in defaults[k_low]:
                stripped_keys.append(k_clean)
                remediation_notes.append(f"Pruned redundant default parameter: '{k_clean}={v_clean}'")
                continue

            # Classify
            classification = cls.classify_parameter(k_clean, v_clean, allowed_facets_set)
            classified.append(classification)

            if classification.category == ParamCategory.TRACKING:
                stripped_keys.append(k_clean)
                remediation_notes.append(f"Stripped tracking parameter '{k_clean}' from canonical target.")
            elif classification.category == ParamCategory.SESSION:
                has_session = True
                stripped_keys.append(k_clean)
                remediation_notes.append(f"Stripped session identifier '{k_clean}' to prevent infinite crawl loop.")
            elif classification.category == ParamCategory.SORTING:
                has_sorting = True
                stripped_keys.append(k_clean)
                remediation_notes.append(f"Sorting parameter '{k_clean}={v_clean}' stripped; canonical points to unsorted view.")
            elif classification.category == ParamCategory.PAGINATION:
                if classification.action == ParamAction.STRIP:
                    stripped_keys.append(k_clean)
                else:
                    preserved_params.append((k_clean, v_clean))
            elif classification.category == ParamCategory.FILTER:
                active_facets.append((k_clean, v_clean))
                preserved_params.append((k_clean, v_clean))
            else:
                preserved_params.append((k_clean, v_clean))

        # Combinatorial Faceted Navigation Policy
        facet_count = len(active_facets)
        if facet_count > max_indexable_facets:
            is_indexable = False
            robots_directive = "noindex, follow"
            remediation_notes.append(
                f"Combinatorial filter trap detected ({facet_count} facets > max {max_indexable_facets}). "
                "Marked page 'noindex, follow' to protect crawl budget."
            )
            # When facets exceed max, strip excess facets from canonical target down to primary facet or base
            if allowed_facets_set:
                # Retain only allowed facets up to max
                filtered_preserved: List[Tuple[str, str]] = []
                retained_facets = 0
                for pk, pv in preserved_params:
                    if pk.lower() in allowed_facets_set and retained_facets < max_indexable_facets:
                        filtered_preserved.append((pk, pv))
                        retained_facets += 1
                    elif any(pk == fk and pv == fv for fk, fv in active_facets):
                        stripped_keys.append(pk)
                    else:
                        filtered_preserved.append((pk, pv))
                preserved_params = filtered_preserved
            else:
                # Strip all facets or keep first facet only
                filtered_preserved = []
                retained_facets = 0
                for pk, pv in preserved_params:
                    if any(pk == fk and pv == fv for fk, fv in active_facets):
                        if retained_facets < max_indexable_facets:
                            filtered_preserved.append((pk, pv))
                            retained_facets += 1
                        else:
                            stripped_keys.append(pk)
                    else:
                        filtered_preserved.append((pk, pv))
                preserved_params = filtered_preserved

        # If page has sorting, mark as non-indexable or canonicalized
        if has_sorting:
            is_indexable = False
            robots_directive = "noindex, follow"

        if has_session:
            remediation_notes.append("Session parameter removed: implement cookie-based session state to eliminate crawl traps.")

        # Sort remaining parameters deterministically (alphabetically by key, then value)
        preserved_params.sort(key=lambda item: (item[0].lower(), item[1]))

        # Build canonical query string
        if preserved_params:
            new_query = urllib.parse.urlencode(preserved_params)
        else:
            new_query = ""

        canonical_url = urllib.parse.urlunsplit((scheme, netloc, path, new_query, ""))
        is_self = (canonical_url == normalized_orig)

        canonical_html = f'<link rel="canonical" href="{canonical_url}" />'
        canonical_header = f'Link: <{canonical_url}>; rel="canonical"'

        preserved_key_list = [p[0] for p in preserved_params]

        return UrlCanonicalizeResponse(
            original_url=normalized_orig,
            canonical_url=canonical_url,
            is_self_canonical=is_self,
            is_indexable=is_indexable,
            robots_directive=robots_directive,
            canonical_html_tag=canonical_html,
            canonical_header=canonical_header,
            classified_params=classified,
            stripped_params=stripped_keys,
            preserved_params=preserved_key_list,
            remediation_notes=remediation_notes,
            evaluated_at=datetime.now(timezone.utc),
        )

    @classmethod
    def audit_faceted_cluster(
        cls,
        urls: List[str],
        allowed_indexable_facets: Optional[List[str]] = None,
        max_indexable_facets: int = 1,
    ) -> FacetedClusterAnalysisResponse:
        """Audits an aggregated batch of URLs to detect crawl budget waste,

        group duplicate variants into canonical clusters, and generate robots.txt disallow rules.
        """
        if not urls:
            raise ValueError("URL list cannot be empty.")

        total_urls = len(urls)
        canonical_groups: Dict[str, List[str]] = {}
        detected_tracking_params: Set[str] = set()
        detected_sorting_params: Set[str] = set()
        detected_session_params: Set[str] = set()

        for raw in urls:
            if raw is None:
                continue
            if not isinstance(raw, str):
                raise ValueError("All URLs in cluster must be strings.")
            if not raw.strip():
                continue
            res = cls.canonicalize_url(
                raw,
                allowed_indexable_facets=allowed_indexable_facets,
                max_indexable_facets=max_indexable_facets,
            )
            canonical_target = res.canonical_url
            if canonical_target not in canonical_groups:
                canonical_groups[canonical_target] = []
            canonical_groups[canonical_target].append(res.original_url)

            # Accumulate discovered problematic parameters
            for c in res.classified_params:
                if c.category == ParamCategory.TRACKING:
                    detected_tracking_params.add(c.param.lower())
                elif c.category == ParamCategory.SORTING:
                    detected_sorting_params.add(c.param.lower())
                elif c.category == ParamCategory.SESSION:
                    detected_session_params.add(c.param.lower())

        unique_canonicals = len(canonical_groups)
        duplicate_urls_count = max(0, total_urls - unique_canonicals)
        waste_ratio = round(duplicate_urls_count / total_urls, 4) if total_urls > 0 else 0.0

        # Risk assessment
        if waste_ratio >= 0.70:
            risk_level = "critical"
        elif waste_ratio >= 0.40:
            risk_level = "high"
        elif waste_ratio >= 0.15:
            risk_level = "moderate"
        else:
            risk_level = "low"

        # Build duplicate clusters sorted by waste
        clusters: List[DuplicateCanonicalGroup] = []
        for target, variants in sorted(canonical_groups.items(), key=lambda x: len(x[1]), reverse=True):
            v_count = len(variants)
            if v_count > 1:
                group_waste = round((v_count - 1) / max(1, duplicate_urls_count) * 100.0, 2)
                clusters.append(
                    DuplicateCanonicalGroup(
                        canonical_url=target,
                        variant_count=v_count,
                        variant_urls=variants[:20],  # cap snippet to top 20
                        waste_percentage=group_waste,
                    )
                )

        # Synthesize robots.txt disallows
        disallows: List[str] = []
        if detected_session_params:
            for s in sorted(detected_session_params):
                disallows.append(f"Disallow: /*?*{s}=*")
        if detected_tracking_params:
            for t in sorted(detected_tracking_params):
                disallows.append(f"Disallow: /*?*{t}=*")
        if detected_sorting_params:
            for s in sorted(detected_sorting_params):
                disallows.append(f"Disallow: /*?*{s}=*")

        recommendations: List[str] = []
        if waste_ratio > 0.30:
            recommendations.append(
                f"Severe crawl budget waste detected ({waste_ratio * 100:.1f}% duplicate variants). "
                "Deploy robots.txt disallows on sorting and session parameters immediately."
            )
        if detected_session_params:
            recommendations.append(
                f"Session parameters ({', '.join(sorted(detected_session_params))}) detected in crawl paths. "
                "Migrate session state into HTTP cookies to eliminate crawler traps."
            )
        if detected_sorting_params:
            recommendations.append(
                f"Sorting parameters ({', '.join(sorted(detected_sorting_params))}) generate duplicate indexable views. "
                "Ensure canonical tags point back to default un-sorted category listings."
            )
        if not recommendations:
            recommendations.append("Crawl budget allocation is healthy. Minimal parameter duplication observed.")

        return FacetedClusterAnalysisResponse(
            total_urls=total_urls,
            unique_canonicals=unique_canonicals,
            duplicate_urls_count=duplicate_urls_count,
            crawl_budget_waste_ratio=waste_ratio,
            crawl_risk_level=risk_level,
            duplicate_clusters=clusters,
            suggested_robots_disallow=disallows,
            recommendations=recommendations,
            analyzed_at=datetime.now(timezone.utc),
        )

    @classmethod
    def get_catalog(cls) -> CanonicalPolicyCatalogResponse:
        """Returns reference catalog of recognized parameters, default actions, and best practices."""
        return CanonicalPolicyCatalogResponse(
            tracking_parameters=sorted(list(cls.TRACKING_PARAMS)),
            session_parameters=sorted(list(cls.SESSION_PARAMS)),
            sorting_parameters=sorted(list(cls.SORTING_PARAMS)),
            pagination_parameters=sorted(list(cls.PAGINATION_PARAMS)),
            default_rules={
                "tracking": "Strip from canonical URL target unconditionally. Do not index.",
                "session": "Strip immediately. Disallow in robots.txt to prevent infinite crawl loops.",
                "sorting": "Strip and canonicalize to base unsorted listing. Mark 'noindex, follow'.",
                "pagination": "Retain parameter for page > 1 with self-referencing canonical. Prune page=1 to base URL.",
                "facets": "Allow single high-value facet to index. Combinations of 2+ facets must be 'noindex, follow'.",
            },
            best_practices=[
                "Always normalize URLs: lowercase scheme and host, eliminate default ports (:80, :443), and drop fragments.",
                "Sort query parameters alphabetically to eliminate ?a=1&b=2 vs ?b=2&a=1 duplicate indexing.",
                "Never point rel='canonical' of paginated pages (page=2, 3...) to page 1. Use self-referential canonicals.",
                "Use robots.txt Disallow for infinite facet combinations and session parameters to conserve search engine crawl budget.",
                "Ensure every canonical URL responds with HTTP 200 and matches the internal linking structure.",
            ],
        )
