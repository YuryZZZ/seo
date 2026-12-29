"""Multi-Region CDN Edge Caching, Stale-While-Revalidate & HTTP Header Security Engine (TASK-097).

Provides enterprise capabilities for:
- Decomposing and validating Cache-Control headers (max-age, s-maxage, stale-while-revalidate, immutable).
- Auditing conditional request validation tokens (ETag, Last-Modified) to enable 304 Not Modified crawl budget savings.
- Assessing critical security and trust headers (HSTS, X-Content-Type-Options, X-Frame-Options, Referrer-Policy, CSP).
- Detecting caching anti-patterns (no-store on static assets, missing s-maxage on HTML, missing stale-while-revalidate, Vary wildcard).
- Scoring edge caching health, security posture, and overall composite score.
- Generating production-ready server and edge CDN configuration blocks (Nginx, Apache, Cloudflare, Next.js).
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple, Any, Union
from datetime import datetime, timezone

from src.api.schemas import (
    CdnResourceType,
    CdnIssueSeverity,
    CdnIssue,
    CacheControlDirectives,
    ConditionalRequestAudit,
    SecurityHeaderAudit,
    CdnAuditRequest,
    CdnAuditResponse,
    CdnBatchItemRequest,
    CdnBatchAuditRequest,
    CdnBatchAuditResponse,
    CdnRuleGenerateRequest,
    CdnRuleGenerateResponse,
    CdnStandardsCatalogResponse,
)


class CdnEngine:
    """Enterprise engine for CDN edge caching optimization, conditional requests, and HTTP header security."""

    # Resource type heuristic mappings by file extension
    EXTENSION_RESOURCE_MAP: Dict[str, CdnResourceType] = {
        ".html": CdnResourceType.HTML,
        ".htm": CdnResourceType.HTML,
        ".php": CdnResourceType.HTML,
        ".asp": CdnResourceType.HTML,
        ".aspx": CdnResourceType.HTML,
        ".js": CdnResourceType.STATIC_ASSET,
        ".mjs": CdnResourceType.STATIC_ASSET,
        ".css": CdnResourceType.STATIC_ASSET,
        ".woff": CdnResourceType.STATIC_ASSET,
        ".woff2": CdnResourceType.STATIC_ASSET,
        ".ttf": CdnResourceType.STATIC_ASSET,
        ".eot": CdnResourceType.STATIC_ASSET,
        ".otf": CdnResourceType.STATIC_ASSET,
        ".png": CdnResourceType.MEDIA,
        ".jpg": CdnResourceType.MEDIA,
        ".jpeg": CdnResourceType.MEDIA,
        ".webp": CdnResourceType.MEDIA,
        ".avif": CdnResourceType.MEDIA,
        ".gif": CdnResourceType.MEDIA,
        ".svg": CdnResourceType.MEDIA,
        ".ico": CdnResourceType.MEDIA,
        ".mp4": CdnResourceType.MEDIA,
        ".webm": CdnResourceType.MEDIA,
        ".mp3": CdnResourceType.MEDIA,
        ".mpeg": CdnResourceType.MEDIA,
        ".json": CdnResourceType.API,
        ".xml": CdnResourceType.API,
    }

    # Content-type heuristic mappings
    CONTENT_TYPE_MAP: Dict[str, CdnResourceType] = {
        "text/html": CdnResourceType.HTML,
        "application/xhtml+xml": CdnResourceType.HTML,
        "application/javascript": CdnResourceType.STATIC_ASSET,
        "text/javascript": CdnResourceType.STATIC_ASSET,
        "text/css": CdnResourceType.STATIC_ASSET,
        "font/woff2": CdnResourceType.STATIC_ASSET,
        "font/woff": CdnResourceType.STATIC_ASSET,
        "font/ttf": CdnResourceType.STATIC_ASSET,
        "image/png": CdnResourceType.MEDIA,
        "image/jpeg": CdnResourceType.MEDIA,
        "image/webp": CdnResourceType.MEDIA,
        "image/avif": CdnResourceType.MEDIA,
        "image/gif": CdnResourceType.MEDIA,
        "image/svg+xml": CdnResourceType.MEDIA,
        "image/x-icon": CdnResourceType.MEDIA,
        "video/mp4": CdnResourceType.MEDIA,
        "audio/mpeg": CdnResourceType.MEDIA,
        "application/json": CdnResourceType.API,
        "application/xml": CdnResourceType.API,
        "application/rss+xml": CdnResourceType.API,
        "application/atom+xml": CdnResourceType.API,
    }

    @classmethod
    def _get_header(cls, headers: Optional[Dict[str, str]], name: str) -> Optional[str]:
        """Case-insensitive header lookup helper."""
        if not headers:
            return None
        target = name.lower()
        for k, v in headers.items():
            if k.lower() == target:
                return v.strip() if isinstance(v, str) else str(v)
        return None

    @classmethod
    def infer_resource_type(cls, url: str, headers: Optional[Dict[str, str]] = None) -> CdnResourceType:
        """Infer CdnResourceType from Content-Type response header or URL file extension."""
        headers_norm = {k.lower(): v for k, v in (headers or {}).items()}
        ct_raw = headers_norm.get("content-type", "")
        if ct_raw:
            ct = ct_raw.split(";")[0].strip().lower()
            if ct in cls.CONTENT_TYPE_MAP:
                return cls.CONTENT_TYPE_MAP[ct]

        # Check URL path extension
        clean_url = url.split("?")[0].split("#")[0].lower()
        for ext, r_type in cls.EXTENSION_RESOURCE_MAP.items():
            if clean_url.endswith(ext):
                return r_type

        # Default fallback is HTML for document endpoints
        return CdnResourceType.HTML

    @classmethod
    def parse_cache_control(cls, raw_cc: Optional[str]) -> CacheControlDirectives:
        """Parse raw Cache-Control header string into structured CacheControlDirectives model."""
        if raw_cc is None or not raw_cc.strip():
            return CacheControlDirectives(raw_value=None)

        raw_str = raw_cc.strip()
        tokens = [t.strip().lower() for t in raw_str.split(",") if t.strip()]

        is_public = False
        is_private = False
        no_cache = False
        no_store = False
        must_revalidate = False
        immutable = False
        max_age: Optional[int] = None
        s_maxage: Optional[int] = None
        stale_while_revalidate: Optional[int] = None
        stale_if_error: Optional[int] = None

        for token in tokens:
            if token == "public":
                is_public = True
            elif token == "private":
                is_private = True
            elif token == "no-cache":
                no_cache = True
            elif token == "no-store":
                no_store = True
            elif token == "must-revalidate":
                must_revalidate = True
            elif token == "immutable":
                immutable = True
            elif token.startswith("max-age="):
                val_str = token.split("=", 1)[1].strip()
                if val_str.isdigit():
                    max_age = int(val_str)
            elif token.startswith("s-maxage=") or token.startswith("s-max-age="):
                val_str = token.split("=", 1)[1].strip()
                if val_str.isdigit():
                    s_maxage = int(val_str)
            elif token.startswith("stale-while-revalidate="):
                val_str = token.split("=", 1)[1].strip()
                if val_str.isdigit():
                    stale_while_revalidate = int(val_str)
            elif token.startswith("stale-if-error="):
                val_str = token.split("=", 1)[1].strip()
                if val_str.isdigit():
                    stale_if_error = int(val_str)

        return CacheControlDirectives(
            raw_value=raw_cc,
            is_public=is_public,
            is_private=is_private,
            no_cache=no_cache,
            no_store=no_store,
            must_revalidate=must_revalidate,
            immutable=immutable,
            max_age=max_age,
            s_maxage=s_maxage,
            stale_while_revalidate=stale_while_revalidate,
            stale_if_error=stale_if_error,
        )

    @classmethod
    def audit_conditional_headers(
        cls,
        headers_or_etag: Any = None,
        last_modified: Optional[str] = None,
    ) -> ConditionalRequestAudit:
        """Inspect ETag and Last-Modified validation tokens to verify 304 crawl efficiency."""
        etag: Optional[str] = None
        if isinstance(headers_or_etag, dict):
            headers_norm = {k.lower(): v for k, v in headers_or_etag.items() if v}
            etag = headers_norm.get("etag")
            last_modified = headers_norm.get("last-modified")
        elif isinstance(headers_or_etag, str):
            etag = headers_or_etag

        etag_clean = etag.strip() if etag and etag.strip() else None
        last_mod_clean = last_modified.strip() if last_modified and last_modified.strip() else None

        is_weak = False
        if etag_clean:
            is_weak = etag_clean.startswith("W/") or etag_clean.startswith("w/")

        supports_304 = bool(etag_clean or last_mod_clean)

        return ConditionalRequestAudit(
            etag=etag_clean,
            is_weak_etag=is_weak,
            last_modified=last_mod_clean,
            supports_304_revalidation=supports_304,
        )

    @classmethod
    def audit_security_headers(cls, headers: Dict[str, str]) -> SecurityHeaderAudit:
        """Audit essential HTTP security headers (HSTS, nosniff, framing, referrer, CSP)."""
        headers_norm = {k.lower(): v.strip() for k, v in headers.items() if v}

        # 1. HSTS
        hsts_raw = headers_norm.get("strict-transport-security")
        hsts_present = bool(hsts_raw)
        hsts_max_age: Optional[int] = None
        hsts_includes_subdomains = False
        hsts_preload = False

        if hsts_raw:
            parts = [p.strip().lower() for p in hsts_raw.split(";")]
            for p in parts:
                if p.startswith("max-age="):
                    val = p.split("=", 1)[1]
                    if val.isdigit():
                        hsts_max_age = int(val)
                elif p == "includesubdomains":
                    hsts_includes_subdomains = True
                elif p == "preload":
                    hsts_preload = True

        # 2. X-Content-Type-Options
        nosniff_raw = headers_norm.get("x-content-type-options", "").lower()
        nosniff_present = "nosniff" in nosniff_raw

        # 3. X-Frame-Options
        x_frame_raw = headers_norm.get("x-frame-options")
        x_frame_val: Optional[str] = None
        if x_frame_raw:
            upper_frame = x_frame_raw.upper().strip()
            if upper_frame in {"DENY", "SAMEORIGIN"}:
                x_frame_val = upper_frame
            else:
                x_frame_val = x_frame_raw.strip()

        # 4. Referrer-Policy
        ref_raw = headers_norm.get("referrer-policy")
        referrer_val = ref_raw.strip().lower() if ref_raw else None

        # 5. CSP
        csp_raw = headers_norm.get("content-security-policy")
        csp_present = bool(csp_raw)

        # Calculate security score
        sec_score = 0.0
        # HSTS: max-age >= 31536000 gives +30, present gives +15
        if hsts_present:
            if hsts_max_age is not None and hsts_max_age >= 31536000:
                sec_score += 30.0
            else:
                sec_score += 15.0
            if hsts_includes_subdomains:
                sec_score += 5.0
            if hsts_preload:
                sec_score += 5.0

        if nosniff_present:
            sec_score += 20.0

        if x_frame_val:
            sec_score += 15.0

        if referrer_val:
            sec_score += 10.0

        if csp_present:
            sec_score += 15.0

        sec_score = min(100.0, max(0.0, sec_score))

        return SecurityHeaderAudit(
            hsts_present=hsts_present,
            hsts_max_age=hsts_max_age,
            hsts_includes_subdomains=hsts_includes_subdomains,
            hsts_preload=hsts_preload,
            nosniff_present=nosniff_present,
            x_frame_options=x_frame_val,
            referrer_policy=referrer_val,
            csp_present=csp_present,
            security_score=round(sec_score, 1),
        )

    @classmethod
    def audit_resource(
        cls,
        url: Optional[str] = None,
        resource_type: Optional[CdnResourceType] = None,
        headers: Optional[Dict[str, str]] = None,
        status_code: int = 200,
        request: Optional[CdnAuditRequest] = None,
        **kwargs: Any,
    ) -> CdnAuditResponse:
        """Perform comprehensive CDN edge caching and security header audit for a single resource."""
        if request is not None or isinstance(url, CdnAuditRequest):
            req = request or url  # type: ignore
            raw_url = req.url
            res_type = req.resource_type
            hdrs = req.headers or {}
            stat = req.status_code
        else:
            raw_url = url or kwargs.get("url_or_request", "")
            res_type = resource_type
            hdrs = headers or {}
            stat = status_code

        clean_url = raw_url.strip() if raw_url else ""
        if not clean_url:
            raise ValueError("Target URL cannot be empty.")

        if res_type is None:
            res_type = cls.infer_resource_type(clean_url, hdrs)

        headers_norm = {k.lower(): v.strip() for k, v in hdrs.items() if v}

        # Parse directives and audits
        cc = cls.parse_cache_control(headers_norm.get("cache-control"))
        cond = cls.audit_conditional_headers(headers_norm)
        sec = cls.audit_security_headers(hdrs)

        # Extract Vary tokens
        vary_raw = headers_norm.get("vary", "")
        vary_tokens = [t.strip() for t in vary_raw.split(",") if t.strip()]

        # Evaluate issues and compute cache score
        issues: List[CdnIssue] = []
        recommendations: List[str] = []
        cache_score = 100.0

        # 1. Check no-store anti-patterns
        if cc.no_store:
            if res_type == CdnResourceType.STATIC_ASSET:
                cache_score -= 45.0
                issues.append(
                    CdnIssue(
                        code="STATIC_ASSET_NO_STORE",
                        severity=CdnIssueSeverity.CRITICAL,
                        message="STATIC_ASSET configured with 'no-store', disabling edge caching and degrading Core Web Vitals.",
                        recommendation="Configure fingerprinted assets with 'Cache-Control: public, max-age=31536000, immutable'.",
                    )
                )
                recommendations.append("Remove 'no-store' from static assets and configure long-lived immutable caching.")
            elif res_type == CdnResourceType.MEDIA:
                cache_score -= 40.0
                issues.append(
                    CdnIssue(
                        code="MEDIA_NO_STORE",
                        severity=CdnIssueSeverity.CRITICAL,
                        message="MEDIA asset configured with 'no-store', destroying Core Web Vitals and image delivery performance.",
                        recommendation="Configure media assets with 'Cache-Control: public, max-age=2592000'.",
                    )
                )
                recommendations.append("Remove 'no-store' from media assets and cache at edge.")
            elif res_type == CdnResourceType.HTML:
                cache_score -= 25.0
                issues.append(
                    CdnIssue(
                        code="HTML_NO_STORE",
                        severity=CdnIssueSeverity.WARNING,
                        message="HTML document configured with 'no-store', forcing full origin generation on every user and bot request.",
                        recommendation="Use 'Cache-Control: public, max-age=0, s-maxage=3600, stale-while-revalidate=86400' for edge caching.",
                    )
                )
                recommendations.append("Enable edge CDN caching for HTML using s-maxage with stale-while-revalidate.")

        # 2. Resource-specific caching checks
        if not cc.no_store:
            if res_type == CdnResourceType.HTML:
                if cc.s_maxage is None or cc.s_maxage == 0:
                    cache_score -= 15.0
                    issues.append(
                        CdnIssue(
                            code="MISSING_S_MAXAGE",
                            severity=CdnIssueSeverity.WARNING,
                            message="HTML missing edge CDN shared TTL ('s-maxage'), forcing origin hits for global visitors.",
                            recommendation="Add 's-maxage=3600' (or higher) to Cache-Control for edge caching.",
                        )
                    )
                    recommendations.append("Add 's-maxage' directive to Cache-Control for HTML edge caching.")
                if cc.stale_while_revalidate is None or cc.stale_while_revalidate == 0:
                    cache_score -= 10.0
                    issues.append(
                        CdnIssue(
                            code="MISSING_STALE_WHILE_REVALIDATE",
                            severity=CdnIssueSeverity.INFO,
                            message="Missing 'stale-while-revalidate' forces edge CDN to block user requests during origin revalidation.",
                            recommendation="Add 'stale-while-revalidate=86400' to serve instant edge cache hits while asynchronously refreshing.",
                        )
                    )
                    recommendations.append("Configure 'stale-while-revalidate' for instant TTFB at the edge.")

            elif res_type == CdnResourceType.STATIC_ASSET:
                if cc.max_age is None or cc.max_age < 2592000:
                    cache_score -= 25.0
                    issues.append(
                        CdnIssue(
                            code="SHORT_STATIC_TTL",
                            severity=CdnIssueSeverity.WARNING,
                            message=f"Static asset max-age ({cc.max_age or 0}s) is below 30 days (2592000s).",
                            recommendation="Set 'Cache-Control: public, max-age=31536000, immutable' for hashed JS, CSS, and web fonts.",
                        )
                    )
                    recommendations.append("Increase static asset browser cache TTL to 1 year (31536000s) and add immutable.")
                if not cc.immutable:
                    cache_score -= 5.0
                    issues.append(
                        CdnIssue(
                            code="MISSING_IMMUTABLE",
                            severity=CdnIssueSeverity.INFO,
                            message="Hashed static asset missing 'immutable' directive, allowing browsers to issue revalidation requests on reload.",
                            recommendation="Append 'immutable' to Cache-Control for fingerprinted static assets.",
                        )
                    )
                    recommendations.append("Add 'immutable' directive to prevent 304 conditional revalidation on page reload.")

            elif res_type == CdnResourceType.MEDIA:
                if cc.max_age is None or cc.max_age < 604800:
                    cache_score -= 20.0
                    issues.append(
                        CdnIssue(
                            code="SHORT_MEDIA_TTL",
                            severity=CdnIssueSeverity.WARNING,
                            message=f"Media asset max-age ({cc.max_age or 0}s) is below 7 days (604800s).",
                            recommendation="Set 'Cache-Control: public, max-age=2592000' (30 days) or higher for media files.",
                        )
                    )
                    recommendations.append("Increase media asset cache TTL to at least 30 days.")

            elif res_type == CdnResourceType.API:
                if cc.is_public and (cc.s_maxage is None or cc.s_maxage == 0):
                    issues.append(
                        CdnIssue(
                            code="API_PUBLIC_MISSING_EDGE_CACHE",
                            severity=CdnIssueSeverity.INFO,
                            message="Public API missing edge CDN caching.",
                            recommendation="Add s-maxage to enable micro-caching at edge.",
                        )
                    )
                    recommendations.append("Add 's-maxage' for public API edge micro-caching.")

        # 3. Conditional Request & Crawl Efficiency Check
        if not cond.supports_304_revalidation and res_type in {CdnResourceType.HTML, CdnResourceType.API}:
            cache_score -= 20.0
            issues.append(
                CdnIssue(
                    code="NO_CONDITIONAL_VALIDATORS",
                    severity=CdnIssueSeverity.WARNING,
                    message="Resource lacks both 'ETag' and 'Last-Modified' headers, preventing 304 Not Modified responses for search engine crawlers.",
                    recommendation="Implement ETag or Last-Modified generation to conserve Googlebot/Bingbot crawl budget.",
                )
            )
            recommendations.append("Provide ETag or Last-Modified header for 304 Not Modified crawl budget savings.")

        # 4. Vary Header Checks
        if any(t == "*" for t in vary_tokens):
            cache_score -= 35.0
            issues.append(
                CdnIssue(
                    code="VARY_WILDCARD",
                    severity=CdnIssueSeverity.CRITICAL,
                    message="'Vary: *' header disables CDN edge caching completely across all providers.",
                    recommendation="Remove 'Vary: *' and specify exact variable headers such as 'Vary: Accept-Encoding'.",
                )
            )
            recommendations.append("Remove 'Vary: *' to restore CDN edge caching functionality.")
        elif res_type in {CdnResourceType.HTML, CdnResourceType.STATIC_ASSET}:
            lower_vary = [t.lower() for t in vary_tokens]
            if "accept-encoding" not in lower_vary:
                cache_score -= 5.0
                issues.append(
                    CdnIssue(
                        code="MISSING_VARY_ACCEPT_ENCODING",
                        severity=CdnIssueSeverity.INFO,
                        message="Missing 'Vary: Accept-Encoding' can cause CDNs to serve uncompressed responses to modern gzip/brotli clients.",
                        recommendation="Configure web server to emit 'Vary: Accept-Encoding'.",
                    )
                )
                recommendations.append("Emit 'Vary: Accept-Encoding' to protect compression cache integrity.")

        # 5. Security Header Warnings
        if not sec.hsts_present:
            issues.append(
                CdnIssue(
                    code="MISSING_HSTS",
                    severity=CdnIssueSeverity.WARNING,
                    message="Strict-Transport-Security (HSTS) header is missing, failing HTTPS enforcement and SEO trust standards.",
                    recommendation="Configure 'Strict-Transport-Security: max-age=31536000; includeSubDomains; preload'.",
                )
            )
            recommendations.append("Enable HSTS with max-age >= 31536000 and includeSubDomains.")
        elif sec.hsts_max_age is not None and sec.hsts_max_age < 31536000:
            issues.append(
                CdnIssue(
                    code="SHORT_HSTS_DURATION",
                    severity=CdnIssueSeverity.INFO,
                    message=f"HSTS max-age ({sec.hsts_max_age}s) is below Google Chrome preload standard (31536000s).",
                    recommendation="Increase HSTS max-age to 31536000 seconds (1 year).",
                )
            )

        if not sec.nosniff_present:
            issues.append(
                CdnIssue(
                    code="MISSING_NOSNIFF",
                    severity=CdnIssueSeverity.WARNING,
                    message="Missing 'X-Content-Type-Options: nosniff' header exposes site to MIME-type sniffing vulnerabilities.",
                    recommendation="Add 'X-Content-Type-Options: nosniff'.",
                )
            )
            recommendations.append("Set 'X-Content-Type-Options: nosniff' across all endpoints.")

        if not sec.csp_present:
            issues.append(
                CdnIssue(
                    code="MISSING_CSP",
                    severity=CdnIssueSeverity.WARNING,
                    message="Content-Security-Policy (CSP) is missing, reducing protection against XSS and unauthorized script injection.",
                    recommendation="Configure Content-Security-Policy header.",
                )
            )

        if sec.x_frame_options is None and not sec.csp_present:
            issues.append(
                CdnIssue(
                    code="MISSING_CLICKJACKING_PROTECTION",
                    severity=CdnIssueSeverity.WARNING,
                    message="Missing both 'X-Frame-Options' and CSP 'frame-ancestors' leaves pages vulnerable to clickjacking.",
                    recommendation="Configure 'X-Frame-Options: SAMEORIGIN' or CSP frame-ancestors.",
                )
            )

        # Normalize scores
        cache_health_score = round(max(0.0, min(100.0, cache_score)), 1)
        security_header_score = sec.security_score
        composite_score = round(cache_health_score * 0.6 + security_header_score * 0.4, 1)

        # Deduplicate recommendations while preserving order
        unique_recs: List[str] = []
        for r in recommendations:
            if r not in unique_recs:
                unique_recs.append(r)

        return CdnAuditResponse(
            url=clean_url,
            resource_type=res_type,
            cache_directives=cc,
            conditional_audit=cond,
            security_audit=sec,
            vary_headers=vary_tokens,
            cache_health_score=cache_health_score,
            security_header_score=security_header_score,
            composite_score=composite_score,
            issues=issues,
            recommendations=unique_recs,
            analyzed_at=datetime.now(timezone.utc),
        )

    @classmethod
    def audit_batch(
        cls,
        items_or_request: Union[List[CdnBatchItemRequest], CdnBatchAuditRequest, None] = None,
        items: Optional[List[CdnBatchItemRequest]] = None,
    ) -> CdnBatchAuditResponse:
        """Audit multiple resources in batch and generate aggregate CDN architecture metrics."""
        batch_items: List[CdnBatchItemRequest] = []
        if isinstance(items_or_request, CdnBatchAuditRequest):
            batch_items = items_or_request.items
        elif isinstance(items_or_request, list):
            batch_items = items_or_request
        elif items is not None:
            batch_items = items

        if not batch_items:
            raise ValueError("Batch items list cannot be empty.")

        results: List[CdnAuditResponse] = []
        total_cache = 0.0
        total_sec = 0.0
        total_comp = 0.0
        critical_count = 0
        all_recs: List[str] = []

        for item in batch_items:
            res = cls.audit_resource(
                url=item.url,
                resource_type=item.resource_type,
                headers=item.headers,
                status_code=item.status_code,
            )
            results.append(res)
            total_cache += res.cache_health_score
            total_sec += res.security_header_score
            total_comp += res.composite_score
            critical_count += sum(1 for iss in res.issues if iss.severity == CdnIssueSeverity.CRITICAL)
            all_recs.extend(res.recommendations)

        n = len(results)
        avg_cache = round(total_cache / n, 1)
        avg_sec = round(total_sec / n, 1)
        avg_comp = round(total_comp / n, 1)

        if avg_comp >= 90.0:
            rating = "excellent"
        elif avg_comp >= 75.0:
            rating = "good"
        elif avg_comp >= 50.0:
            rating = "suboptimal"
        else:
            rating = "poor"

        # Unique systemic recommendations
        seen: Set[str] = set()
        systemic_recs: List[str] = []

        if avg_cache < 70.0:
            rec_cache = "Audit origin cache headers and configure edge CDN reverse proxies to cache static and document content."
            seen.add(rec_cache)
            systemic_recs.append(rec_cache)

        if avg_sec < 70.0:
            rec_sec = "Deploy baseline security headers (HSTS, nosniff, framing, CSP) across all endpoints."
            seen.add(rec_sec)
            systemic_recs.append(rec_sec)

        for r in all_recs:
            if r not in seen:
                seen.add(r)
                systemic_recs.append(r)

        return CdnBatchAuditResponse(
            total_resources_audited=n,
            average_cache_score=avg_cache,
            average_security_score=avg_sec,
            average_composite_score=avg_comp,
            caching_efficiency_rating=rating,
            critical_issues_count=critical_count,
            results=results,
            systemic_recommendations=systemic_recs,
            analyzed_at=datetime.now(timezone.utc),
        )

    @classmethod
    def generate_rules(cls, request: CdnRuleGenerateRequest) -> CdnRuleGenerateResponse:
        """Generate production server configuration snippets for Nginx, Apache, Cloudflare, and Next.js."""
        # Build Cache-Control directive string
        cc_parts: List[str] = []
        if request.is_public:
            cc_parts.append("public")
        else:
            cc_parts.append("private")

        cc_parts.append(f"max-age={request.max_age}")

        if request.s_maxage is not None:
            cc_parts.append(f"s-maxage={request.s_maxage}")

        if request.stale_while_revalidate is not None:
            cc_parts.append(f"stale-while-revalidate={request.stale_while_revalidate}")

        if request.stale_if_error is not None:
            cc_parts.append(f"stale-if-error={request.stale_if_error}")

        if request.immutable:
            cc_parts.append("immutable")

        cache_control_val = ", ".join(cc_parts)

        # 1. Nginx snippet
        if request.resource_type == CdnResourceType.STATIC_ASSET:
            nginx_lines = [
                f"# Nginx configuration for {request.resource_type.value.upper()}",
                "location ~* \\.(?:css|js|woff2?|ttf|eot|png|jpe?g|webp|avif|ico|svg)$ {",
                f"    add_header Cache-Control \"{cache_control_val}\" always;",
            ]
            if request.enable_hsts:
                nginx_lines.append("    add_header Strict-Transport-Security \"max-age=31536000; includeSubDomains; preload\" always;")
            if request.enable_nosniff:
                nginx_lines.append("    add_header X-Content-Type-Options \"nosniff\" always;")
            if request.referrer_policy:
                nginx_lines.append(f"    add_header Referrer-Policy \"{request.referrer_policy}\" always;")
            nginx_lines.append("    add_header Vary \"Accept-Encoding\" always;")
            nginx_lines.append("}")
        else:
            nginx_lines = [
                f"# Nginx configuration for {request.resource_type.value.upper()}",
                f"add_header Cache-Control \"{cache_control_val}\" always;",
            ]
            if request.enable_hsts:
                nginx_lines.append("add_header Strict-Transport-Security \"max-age=31536000; includeSubDomains; preload\" always;")
            if request.enable_nosniff:
                nginx_lines.append("add_header X-Content-Type-Options \"nosniff\" always;")
            if request.referrer_policy:
                nginx_lines.append(f"add_header Referrer-Policy \"{request.referrer_policy}\" always;")
            nginx_lines.append("add_header Vary \"Accept-Encoding\" always;")
        nginx_config = "\n".join(nginx_lines)

        # 2. Apache .htaccess snippet
        apache_lines = [
            f"# Apache .htaccess configuration for {request.resource_type.value.upper()}",
            "<IfModule mod_headers.c>",
            f"    Header set Cache-Control \"{cache_control_val}\"",
        ]
        if request.enable_hsts:
            apache_lines.append("    Header always set Strict-Transport-Security \"max-age=31536000; includeSubDomains; preload\"")
        if request.enable_nosniff:
            apache_lines.append("    Header always set X-Content-Type-Options \"nosniff\"")
        if request.referrer_policy:
            apache_lines.append(f"    Header set Referrer-Policy \"{request.referrer_policy}\"")
        apache_lines.append("    Header append Vary \"Accept-Encoding\"")
        apache_lines.append("</IfModule>")
        apache_htaccess = "\n".join(apache_lines)

        # 3. Cloudflare _headers format
        path_pattern = "/*"
        if request.resource_type == CdnResourceType.STATIC_ASSET:
            path_pattern = "/_next/static/*"
        elif request.resource_type == CdnResourceType.MEDIA:
            path_pattern = "/images/*"
        elif request.resource_type == CdnResourceType.API:
            path_pattern = "/api/*"

        cf_lines = [
            f"# Cloudflare Pages _headers rule for {request.resource_type.value.upper()}",
            path_pattern,
            f"  Cache-Control: {cache_control_val}",
        ]
        if request.enable_hsts:
            cf_lines.append("  Strict-Transport-Security: max-age=31536000; includeSubDomains; preload")
        if request.enable_nosniff:
            cf_lines.append("  X-Content-Type-Options: nosniff")
        if request.referrer_policy:
            cf_lines.append(f"  Referrer-Policy: {request.referrer_policy}")
        cloudflare_headers = "\n".join(cf_lines)

        # 4. Next.js headers config snippet
        nextjs_source = path_pattern
        if request.resource_type == CdnResourceType.STATIC_ASSET:
            nextjs_source = "/assets/(.*)"

        nextjs_lines = [
            f"// next.config.js headers configuration for {request.resource_type.value.upper()}",
            "module.exports = {",
            "  async headers() {",
            "    return [",
            "      {",
            f"        source: '{nextjs_source}',",
            "        headers: [",
            f"          {{ key: 'Cache-Control', value: '{cache_control_val}' }},",
        ]
        if request.enable_hsts:
            nextjs_lines.append("          { key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains; preload' },")
        if request.enable_nosniff:
            nextjs_lines.append("          { key: 'X-Content-Type-Options', value: 'nosniff' },")
        if request.referrer_policy:
            nextjs_lines.append(f"          {{ key: 'Referrer-Policy', value: '{request.referrer_policy}' }},")
        nextjs_lines.append("        ],")
        nextjs_lines.append("      },")
        nextjs_lines.append("    ];")
        nextjs_lines.append("  },")
        nextjs_lines.append("};")
        nextjs_headers_config = "\n".join(nextjs_lines)

        return CdnRuleGenerateResponse(
            nginx_config=nginx_config,
            apache_htaccess=apache_htaccess,
            cloudflare_headers=cloudflare_headers,
            nextjs_headers_config=nextjs_headers_config,
        )

    @classmethod
    def get_standards(cls) -> CdnStandardsCatalogResponse:
        """Return authoritative standards reference for CDN edge caching and security headers."""
        optimal_ttls: Dict[str, Dict[str, Any]] = {
            "html": {
                "max_age": 0,
                "s_maxage": 3600,
                "stale_while_revalidate": 86400,
                "stale_if_error": 604800,
                "description": "Short or zero client browser cache, 1-hour CDN edge cache, 24-hour background revalidation.",
            },
            "static_asset": {
                "max_age": 31536000,
                "s_maxage": 31536000,
                "immutable": True,
                "description": "1 year immutable caching for fingerprinted/hashed JavaScript, CSS, and web fonts.",
            },
            "media": {
                "max_age": 2592000,
                "s_maxage": 7776000,
                "stale_while_revalidate": 604800,
                "description": "30-day browser cache, 90-day edge cache, 7-day stale-while-revalidate for images and video.",
            },
            "api": {
                "max_age": 0,
                "s_maxage": 60,
                "stale_while_revalidate": 120,
                "description": "Micro-caching (60 seconds) at edge for read-only public API endpoints.",
            },
        }

        conditional_guide = {
            "ETag": "Cryptographic entity tag (weak W/ or strong) allowing 304 Not Modified responses on revalidation.",
            "Last-Modified": "RFC 7231 / IMF-fixdate timestamp enabling If-Modified-Since bot validation and crawl budget savings.",
            "304_Benefit": "Googlebot and Bingbot consume 95% less bandwidth and zero rendering budget when receiving 304 Not Modified.",
        }

        security_standards: Dict[str, Dict[str, Any]] = {
            "Strict-Transport-Security": {
                "recommended": "max-age=31536000; includeSubDomains; preload",
                "purpose": "Enforces HTTPS connections and prevents SSL-stripping man-in-the-middle attacks.",
            },
            "X-Content-Type-Options": {
                "recommended": "nosniff",
                "purpose": "Blocks MIME-type sniffing, preventing executable script execution from image or text files.",
            },
            "X-Frame-Options": {
                "recommended": "SAMEORIGIN",
                "purpose": "Mitigates clickjacking attacks by forbidding iframe embedding from unauthorized origins.",
            },
            "Referrer-Policy": {
                "recommended": "strict-origin-when-cross-origin",
                "purpose": "Protects sensitive user privacy in URLs while transmitting referrer data across same-origin requests.",
            },
            "Content-Security-Policy": {
                "recommended": "default-src 'self'; frame-ancestors 'self'",
                "purpose": "Controls resource origins to stop cross-site scripting (XSS) and code injection.",
            },
        }

        anti_patterns: List[Dict[str, str]] = [
            {
                "pattern": "STATIC_ASSET_NO_STORE",
                "impact": "CRITICAL: Forces complete re-download of heavy JS/CSS/image files on every page navigation, destroying LCP and INP.",
                "fix": "Use hashed asset filenames and set 'Cache-Control: public, max-age=31536000, immutable'.",
            },
            {
                "pattern": "MISSING_S_MAXAGE",
                "impact": "HIGH: Every page hit reaches the origin server worldwide, increasing TTFB and server infrastructure costs.",
                "fix": "Add 's-maxage=3600' to Cache-Control for edge CDN caching.",
            },
            {
                "pattern": "MISSING_STALE_WHILE_REVALIDATE",
                "impact": "MEDIUM: Edge CDN drops cached snapshot on expiry and makes visitor wait synchronously for origin generation.",
                "fix": "Append 'stale-while-revalidate=86400' to allow instant delivery while updating in the background.",
            },
            {
                "pattern": "VARY_WILDCARD",
                "impact": "CRITICAL: 'Vary: *' disables CDN edge caching completely across all Cloudflare, CloudFront, and Fastly nodes.",
                "fix": "Specify discrete headers like 'Vary: Accept-Encoding'.",
            },
            {
                "pattern": "NO_CONDITIONAL_VALIDATORS",
                "impact": "HIGH: Crawlers cannot use 304 Not Modified, exhausting crawl budget on unchanged pages.",
                "fix": "Generate ETag or Last-Modified headers on origin server.",
            },
            {
                "pattern": "NO_COMPRESSION_VARY",
                "impact": "MEDIUM: Missing 'Vary: Accept-Encoding' can lead to serving uncompressed responses or corrupted cache entries.",
                "fix": "Ensure web server and CDN include 'Vary: Accept-Encoding' on all compressible text/html/css/js payloads.",
            },
        ]

        return CdnStandardsCatalogResponse(
            optimal_ttls=optimal_ttls,
            conditional_headers_guide=conditional_guide,
            security_headers_standards=security_standards,
            anti_patterns_guide=anti_patterns,
        )

    # Aliases
    get_catalog = get_standards


# Alias for backward compatibility
CdnCacheEngine = CdnEngine
