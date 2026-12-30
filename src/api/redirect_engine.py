"""HTTP Redirect Chain, Canonical Graph & PageRank Leak Resolution Engine (TASK-094)."""

import json
import logging
import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    RedirectBatchAuditRequest,
    RedirectBatchAuditResponse,
    RedirectHop,
    RedirectIssueType,
    RedirectPair,
    RedirectRuleGenerateRequest,
    RedirectRuleGenerateResponse,
    RedirectStandardsCatalogResponse,
    RedirectTraceRequest,
    RedirectTraceResult,
    ServerRuleFormat,
)

logger = logging.getLogger(__name__)


class RedirectEngine:
    """Enterprise engine for analyzing redirect chains, circular loops, PageRank preservation, and canonical graphs."""

    STATUS_CODE_REFERENCE: Dict[str, str] = {
        "301": "Moved Permanently: Recommended standard for permanent relocations. Consolidates ~98-100% PageRank/equity.",
        "308": "Permanent Redirect: Modern RFC 7538 equivalent to 301, explicitly preserving HTTP request method (e.g. POST).",
        "302": "Found / Temporary: Instructs search engines that relocation is temporary. Often fails to pass full PageRank.",
        "307": "Temporary Redirect: Modern equivalent to 302, strictly preserving HTTP request method without equity consolidation.",
        "303": "See Other: Forces GET retrieval for subsequent requests, commonly utilized in POST-redirect-GET web flows.",
        "404": "Not Found: Destination resource does not exist. Results in 100% link equity dissipation and crawl budget waste.",
        "410": "Gone: Permanently removed. Informs Googlebot to purge the URL from the index faster than a standard 404.",
        "500/503": "Server Error / Unavailable: Indicates infrastructure failures, preventing indexing and passing zero equity.",
    }

    PAGERANK_PRESERVATION_GUIDELINES: Dict[str, str] = {
        "1-Hop 301/308": "98-100% link equity preserved. Search engines update canonical index within standard crawl cycles.",
        "2-Hop Chain": "~85-90% link equity preserved. Crawl delay increases by 1 round-trip latency.",
        "3+ Hop Chain": "~60-75% link equity preserved. Severe crawl budget exhaustion; mobile spiders may abandon request.",
        "5+ Hop Chain": "Critical failure: Googlebot limits automatic redirect following to 5 hops, causing indexing failure.",
        "Temporary (302/307) Hop": "Equity consolidation blocked or delayed; canonical URL may remain bound to old source URL.",
        "Broken Endpoints (4xx/5xx)": "0% link equity preserved. Inbound backlink value permanently evaporated.",
        "Redirect to Non-Canonical": "Index confusion: search engines must reconcile conflicting signals between 301 destination and canonical target.",
    }

    CRAWLER_LIMITS: Dict[str, str] = {
        "Googlebot Limit": "Ceases following redirect chains after 5 sequential hops in a single crawl attempt.",
        "Bingbot Limit": "Limits redirect processing depth to 5 hops; penalizes high latency response chains.",
        "Browser Latency Budget": "Each redirect adds 50-250ms of network TTFB, degrading Core Web Vitals (LCP) and user conversion.",
    }

    SERVER_SYNTAX_TEMPLATES: Dict[str, str] = {
        "nginx": "rewrite ^/old-path$ /new-path permanent;",
        "apache": "Redirect 301 /old-path https://example.com/new-path",
        "cloudflare": '{\n  "source_url": "https://example.com/old",\n  "target_url": "https://example.com/new",\n  "status_code": 301\n}',
        "nextjs": '{\n  source: "/old-path",\n  destination: "/new-path",\n  permanent: true\n}',
    }

    @staticmethod
    def _has_control_chars(value: str) -> bool:
        return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)

    @classmethod
    def _parse_url_checked(cls, raw_url: str, field_name: str = "URL"):
        """Parse URL safely, rejecting non-strings, control chars, malformed IPv6, and out-of-range ports."""
        if not isinstance(raw_url, str):
            raise ValueError(f"{field_name} must be a string.")
        cleaned = raw_url.strip()
        if cls._has_control_chars(cleaned):
            raise ValueError(f"{field_name} must not contain control characters.")
        try:
            parsed = urlparse(cleaned)
            _ = parsed.port
        except ValueError as exc:
            raise ValueError(f"Malformed {field_name} '{cleaned}': {exc}") from exc
        return parsed

    @staticmethod
    def normalize_url(url: Optional[str]) -> str:
        """Normalize URL for consistent path, case, and trailing slash comparison."""
        if url is None:
            return ""
        if not isinstance(url, str):
            raise ValueError("URL must be a string.")
        cleaned = url.strip()
        if not cleaned:
            return ""
        parsed = RedirectEngine._parse_url_checked(cleaned, "URL")
        scheme = parsed.scheme.lower() if parsed.scheme else "https"
        netloc = parsed.netloc.lower()
        path = parsed.path or "/"

        # Normalize trailing slash for paths beyond root
        if len(path) > 1 and path.endswith("/"):
            path = path.rstrip("/")

        query = f"?{parsed.query}" if parsed.query else ""
        return f"{scheme}://{netloc}{path}{query}" if netloc else f"{path}{query}"

    @classmethod
    def is_trailing_slash_or_case_only(cls, url1: str, url2: str) -> bool:
        """Check if two URLs differ strictly by trailing slash or character casing."""
        norm1 = cls.normalize_url(url1)
        norm2 = cls.normalize_url(url2)
        return norm1.lower() == norm2.lower() and url1 != url2

    @classmethod
    def trace_path(cls, request: RedirectTraceRequest) -> RedirectTraceResult:
        """Trace a sequence of redirect hops, detect loops/chains, and measure PageRank equity dissipation."""
        initial_url = request.initial_url.strip()
        if initial_url:
            cls._parse_url_checked(initial_url, "initial_url")
        hops = request.hops or []
        canonical_target = request.final_canonical_url.strip() if request.final_canonical_url else None
        if canonical_target:
            cls._parse_url_checked(canonical_target, "final_canonical_url")

        issues: List[RedirectIssueType] = []
        issue_descriptions: List[str] = []

        if not hops:
            # Zero-hop direct request
            final_url = initial_url
            canonical_aligned = True
            estimated_loss = 0.0

            if canonical_target and cls.normalize_url(canonical_target) != cls.normalize_url(final_url):
                issues.append(RedirectIssueType.CANONICAL_MISMATCH)
                issue_descriptions.append(
                    f"Page has rel='canonical' targeting '{canonical_target}' instead of self URL '{final_url}'."
                )
                canonical_aligned = False
                estimated_loss = 15.0

            return RedirectTraceResult(
                initial_url=initial_url,
                final_url=final_url,
                hop_count=0,
                has_loop=False,
                final_status_code=200,
                issues=issues,
                issue_descriptions=issue_descriptions,
                estimated_equity_loss_pct=estimated_loss,
                direct_redirect_target=None,
                canonical_aligned=canonical_aligned,
                total_latency_ms=0.0,
            )

        # Multi-hop traversal and loop detection
        visited_urls: Set[str] = {cls.normalize_url(initial_url)}
        has_loop = False
        total_latency = 0.0
        final_url = initial_url
        final_status = 200

        for i, hop in enumerate(hops):
            from_norm = cls.normalize_url(hop.from_url)
            to_norm = cls.normalize_url(hop.to_url)
            final_url = hop.to_url.strip()
            final_status = hop.status_code
            if hop.latency_ms:
                total_latency += hop.latency_ms

            # Loop check
            if to_norm in visited_urls or to_norm == from_norm:
                has_loop = True
                if RedirectIssueType.REDIRECT_LOOP not in issues:
                    issues.append(RedirectIssueType.REDIRECT_LOOP)
                    issue_descriptions.append(
                        f"Circular redirect loop detected: URL '{hop.to_url}' cycles back to a previously visited endpoint."
                    )
                break

            visited_urls.add(to_norm)

            # Protocol downgrade check
            if hop.from_url.lower().startswith("https://") and hop.to_url.lower().startswith("http://"):
                if RedirectIssueType.PROTOCOL_DOWNGRADE not in issues:
                    issues.append(RedirectIssueType.PROTOCOL_DOWNGRADE)
                    issue_descriptions.append(
                        f"Insecure protocol downgrade detected in hop {i + 1}: '{hop.from_url}' redirects to non-HTTPS '{hop.to_url}'."
                    )

            # Temporary redirect check
            if hop.status_code in [302, 303, 307]:
                if RedirectIssueType.TEMPORARY_REDIRECT_LEAK not in issues:
                    issues.append(RedirectIssueType.TEMPORARY_REDIRECT_LEAK)
                    issue_descriptions.append(
                        f"Temporary redirect ({hop.status_code}) used at hop {i + 1}. Should be permanent 301 to preserve link equity."
                    )

        hop_count = len(hops)

        # Excessive chain check (>1 hop)
        if hop_count >= 2:
            issues.append(RedirectIssueType.EXCESSIVE_CHAIN)
            severity = "Critical" if hop_count >= 4 else "Warning"
            issue_descriptions.append(
                f"{severity}: Redirect chain spans {hop_count} hops from '{initial_url}' to '{final_url}'. Consolidate into 1 hop."
            )

        # Trailing slash / casing inefficiency
        if hop_count == 1 and cls.is_trailing_slash_or_case_only(hops[0].from_url, hops[0].to_url):
            issues.append(RedirectIssueType.TRAILING_SLASH_INCONSISTENCY)
            issue_descriptions.append(
                "Superfluous redirect solely addressing trailing slash or URL casing differences."
            )

        # Terminal status code checks
        if final_status in [404, 410, 500, 502, 503, 504]:
            issues.append(RedirectIssueType.BROKEN_REDIRECT)
            issue_descriptions.append(
                f"Broken redirect destination: final endpoint returned HTTP status {final_status}."
            )

        # Canonical alignment check
        canonical_aligned = True
        if canonical_target and not has_loop and final_status not in [404, 410, 500, 502, 503]:
            if cls.normalize_url(canonical_target) != cls.normalize_url(final_url):
                issues.append(RedirectIssueType.CANONICAL_MISMATCH)
                issue_descriptions.append(
                    f"Redirect points to '{final_url}', but page canonical tag targets '{canonical_target}'. Redirect directly to canonical target."
                )
                canonical_aligned = False

        # Equity loss calculation
        if has_loop or RedirectIssueType.BROKEN_REDIRECT in issues:
            estimated_loss = 100.0
        else:
            # Baseline loss for 1 hop: ~2%
            loss = 2.0
            if hop_count > 1:
                # 12% additional loss per extra hop
                loss += (hop_count - 1) * 12.0
            if RedirectIssueType.TEMPORARY_REDIRECT_LEAK in issues:
                loss += 20.0
            if RedirectIssueType.CANONICAL_MISMATCH in issues:
                loss += 15.0
            if RedirectIssueType.PROTOCOL_DOWNGRADE in issues:
                loss += 10.0
            estimated_loss = round(min(95.0, loss), 1)

        # Direct 1-hop recommendation target
        direct_target: Optional[str] = None
        if not has_loop and RedirectIssueType.BROKEN_REDIRECT not in issues:
            if canonical_target and not canonical_aligned:
                direct_target = canonical_target
            elif hop_count > 1 or issues:
                direct_target = final_url

        return RedirectTraceResult(
            initial_url=initial_url,
            final_url=final_url,
            hop_count=hop_count,
            has_loop=has_loop,
            final_status_code=final_status,
            issues=issues,
            issue_descriptions=issue_descriptions,
            estimated_equity_loss_pct=estimated_loss,
            direct_redirect_target=direct_target,
            canonical_aligned=canonical_aligned,
            total_latency_ms=round(total_latency, 2),
        )

    @classmethod
    def audit_batch(cls, request: RedirectBatchAuditRequest) -> RedirectBatchAuditResponse:
        """Audit a collection of redirect paths, tallying anti-patterns, equity loss, and global health."""
        traces = request.traces or []
        if not traces:
            return RedirectBatchAuditResponse(
                total_traces=0,
                clean_count=0,
                chained_count=0,
                loop_count=0,
                broken_count=0,
                overall_health_score=100.0,
                average_equity_preservation_pct=100.0,
                trace_results=[],
                recommendations=["No redirect traces provided for audit."],
            )

        results: List[RedirectTraceResult] = []
        clean_count = 0
        chained_count = 0
        loop_count = 0
        broken_count = 0
        total_loss = 0.0

        for req in traces:
            res = cls.trace_path(req)
            results.append(res)
            total_loss += res.estimated_equity_loss_pct

            if res.has_loop:
                loop_count += 1
            elif RedirectIssueType.BROKEN_REDIRECT in res.issues:
                broken_count += 1
            elif res.hop_count >= 2:
                chained_count += 1
            elif not res.issues:
                clean_count += 1

        total_traces = len(traces)
        avg_equity_preservation = round(max(0.0, 100.0 - (total_loss / total_traces)), 1)

        # Health score calculation: 100 baseline minus penalties
        loop_penalty = (loop_count / total_traces) * 50.0
        broken_penalty = (broken_count / total_traces) * 40.0
        chain_penalty = (chained_count / total_traces) * 25.0
        health_score = round(max(0.0, min(100.0, 100.0 - (loop_penalty + broken_penalty + chain_penalty))), 1)

        # Actionable recommendations
        recommendations: List[str] = []
        if loop_count > 0:
            recommendations.append(
                f"CRITICAL: Break {loop_count} circular redirect loop(s) immediately to restore search index access."
            )
        if broken_count > 0:
            recommendations.append(
                f"HIGH: Correct {broken_count} broken redirect(s) pointing to 4xx/5xx endpoints to halt link equity waste."
            )
        if chained_count > 0:
            recommendations.append(
                f"MEDIUM: Flatten {chained_count} multi-hop redirect chain(s) into direct 1-hop 301 rewrite rules."
            )
        temp_leaks = sum(1 for r in results if RedirectIssueType.TEMPORARY_REDIRECT_LEAK in r.issues)
        if temp_leaks > 0:
            recommendations.append(
                f"MEDIUM: Upgrade {temp_leaks} temporary redirect(s) (302/307) to permanent 301 to pass full PageRank."
            )
        canonical_conflicts = sum(1 for r in results if RedirectIssueType.CANONICAL_MISMATCH in r.issues)
        if canonical_conflicts > 0:
            recommendations.append(
                f"RECOMMENDED: Re-point {canonical_conflicts} redirect(s) to match the final destination's rel='canonical' URL."
            )
        if not recommendations:
            recommendations.append("All audited redirect sequences are clean, optimal, and preserve maximal PageRank equity.")

        return RedirectBatchAuditResponse(
            total_traces=total_traces,
            clean_count=clean_count,
            chained_count=chained_count,
            loop_count=loop_count,
            broken_count=broken_count,
            overall_health_score=health_score,
            average_equity_preservation_pct=avg_equity_preservation,
            trace_results=results,
            recommendations=recommendations,
        )

    @classmethod
    def generate_server_rules(cls, request: RedirectRuleGenerateRequest) -> RedirectRuleGenerateResponse:
        """Generate direct 1-hop server configuration syntax for Nginx, Apache, Cloudflare, or Next.js."""
        pairs = request.redirect_pairs or []
        fmt = request.format
        status_code = request.status_code

        if not pairs:
            raise ValueError("At least one redirect pair must be provided to generate server rules.")

        lines: List[str] = []
        ext = "conf"

        if fmt == ServerRuleFormat.NGINX:
            ext = "conf"
            flag = "permanent" if status_code in [301, 308] else "redirect"
            lines.append(f"# Nginx 1-Hop Rewrite Directives (HTTP {status_code})")
            lines.append("# Auto-generated by Antigravity SEO/GEO Engine\n")
            for pair in pairs:
                src_parsed = cls._parse_url_checked(pair.source, "redirect source")
                cls._parse_url_checked(pair.target, "redirect target")
                src_path = src_parsed.path or pair.source.strip()
                tgt = pair.target.strip()
                # Escape regex characters in source path
                escaped_src = re.escape(src_path)
                lines.append(f"rewrite ^{escaped_src}$ {tgt} {flag};")
            content = "\n".join(lines)

        elif fmt == ServerRuleFormat.APACHE:
            ext = "htaccess"
            lines.append(f"# Apache .htaccess 301/Redirect Directives")
            lines.append("# Auto-generated by Antigravity SEO/GEO Engine\n")
            lines.append("RewriteEngine On")
            for pair in pairs:
                src_parsed = cls._parse_url_checked(pair.source, "redirect source")
                cls._parse_url_checked(pair.target, "redirect target")
                src_path = src_parsed.path or pair.source.strip()
                tgt = pair.target.strip()
                lines.append(f"Redirect {status_code} {src_path} {tgt}")
            content = "\n".join(lines)

        elif fmt == ServerRuleFormat.CLOUDFLARE:
            ext = "json"
            cf_rules = []
            for pair in pairs:
                cls._parse_url_checked(pair.source, "redirect source")
                cls._parse_url_checked(pair.target, "redirect target")
                cf_rules.append({
                    "source_url": pair.source.strip(),
                    "target_url": pair.target.strip(),
                    "status_code": status_code,
                    "preserve_query_string": True,
                    "include_subdomains": False,
                    "subpath_matching": False,
                })
            content = json.dumps(cf_rules, indent=2)

        elif fmt == ServerRuleFormat.NEXTJS:
            ext = "js"
            next_rules = []
            for pair in pairs:
                src_parsed = cls._parse_url_checked(pair.source, "redirect source")
                tgt_parsed = cls._parse_url_checked(pair.target, "redirect target")
                src_path = src_parsed.path or pair.source.strip()
                tgt_path = tgt_parsed.path or pair.target.strip()
                next_rules.append({
                    "source": src_path,
                    "destination": tgt_path,
                    "permanent": status_code in [301, 308],
                })
            content = f"// Next.js Redirects Configuration (next.config.js)\nmodule.exports = {{\n  async redirects() {{\n    return {json.dumps(next_rules, indent=6)};\n  }},\n}};"

        else:
            raise ValueError(f"Unsupported server configuration format: {fmt}")

        return RedirectRuleGenerateResponse(
            format=fmt,
            status_code=status_code,
            rule_count=len(pairs),
            configuration_content=content,
            file_extension=ext,
        )

    @classmethod
    def get_standards_catalog(cls) -> RedirectStandardsCatalogResponse:
        """Retrieve authoritative guide on HTTP redirects, PageRank preservation, and crawler limitations."""
        return RedirectStandardsCatalogResponse(
            status_code_reference=cls.STATUS_CODE_REFERENCE,
            pagerank_preservation_guidelines=cls.PAGERANK_PRESERVATION_GUIDELINES,
            server_syntax_templates=cls.SERVER_SYNTAX_TEMPLATES,
            crawler_limits=cls.CRAWLER_LIMITS,
        )
