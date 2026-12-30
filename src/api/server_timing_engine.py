"""W3C Server-Timing, HTTP 103 Early Hints, Resource Hints & Critical Request Chain Engine (TASK-106).

Provides:
- W3C Server-Timing header parser (RFC / W3C Recommendation) with multi-stage attribution.
- TTFB vs server execution latency decomposition (database, caching, SSR, auth, upstream).
- Resource Hint anti-pattern diagnostics (missing crossorigin on font preload, missing 'as',
  redundant dns-prefetch, excessive preconnects >3, preload/prefetch collisions).
- Critical Request Chain (CRC) depth, weight, and serial latency estimation.
- RFC 8297 HTTP 103 Early Hints synthesis and multi-platform rule generation
  (Cloudflare Workers, Nginx, Apache, Next.js).
- Authoritative reference standards and Core Web Vitals thresholds.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    CriticalRequestNode,
    EarlyHintsGenerationRequest,
    EarlyHintsGenerationResponse,
    ResourceHintAuditRequest,
    ResourceHintAuditResponse,
    ResourceHintItem,
    ResourceHintType,
    ServerTimingAuditRequest,
    ServerTimingAuditResponse,
    ServerTimingMetric,
    ServerTimingStandardsResponse,
)


class ServerTimingEngine:
    """Core analytical engine for Server-Timing, Early Hints, and Resource Hints."""

    # Category keyword mapping for server-side metrics
    CATEGORY_KEYWORDS: Dict[str, List[str]] = {
        "database": ["db", "sql", "query", "postgres", "postgresql", "mysql", "mongo", "dynamo", "sqlite", "prisma", "hibernate"],
        "caching": ["cache", "redis", "memcached", "varnish", "cdn", "hit", "edge", "fastly", "cloudflare"],
        "rendering": ["render", "template", "ssr", "view", "jsx", "html", "dom", "liquid", "pug"],
        "authentication": ["auth", "session", "token", "jwt", "oauth", "permission", "user", "login"],
        "upstream_network": ["api", "gateway", "upstream", "proxy", "backend", "fetch", "http", "grpc", "microservice"],
    }

    # Authoritative thresholds for Core Web Vitals and TTFB
    TTFB_BENCHMARKS_MS = {
        "good": 800.0,
        "needs_improvement": 1800.0,
        "poor": 1800.0,
    }

    SLOW_SERVER_THRESHOLD_MS = 500.0
    MAX_RECOMMENDED_PRECONNECT_COUNT = 3
    MAX_CRITICAL_CHAIN_DEPTH = 2
    MAX_CRITICAL_TRANSFER_KB = 150.0

    def parse_server_timing(self, header: str) -> List[ServerTimingMetric]:
        """Parse raw W3C Server-Timing header into structured metrics.

        Syntax: metric_name;dur=123.4;desc="Description", cache;desc="HIT"
        """
        if not header or not header.strip():
            return []

        metrics: List[ServerTimingMetric] = []
        # Split on commas that are not inside quotation marks
        raw_tokens = self._split_header_tokens(header.strip())

        for token in raw_tokens:
            token = token.strip()
            if not token:
                continue

            parts = [p.strip() for p in token.split(";") if p.strip()]
            if not parts:
                continue

            name = parts[0]
            duration_ms: Optional[float] = None
            description: Optional[str] = None

            for param in parts[1:]:
                if "=" in param:
                    key, val = param.split("=", 1)
                    key = key.strip().lower()
                    val = val.strip().strip('"\'')
                    if key == "dur":
                        try:
                            duration_ms = max(0.0, float(val))
                        except (ValueError, TypeError):
                            duration_ms = None
                    elif key == "desc":
                        description = val
                else:
                    # Parameter without value
                    pass

            category = self._classify_category(name, description)
            metrics.append(
                ServerTimingMetric(
                    name=name,
                    duration_ms=duration_ms,
                    description=description,
                    category=category,
                )
            )

        return metrics

    def _split_header_tokens(self, header: str) -> List[str]:
        """Split a header string by commas, respecting quoted strings."""
        tokens: List[str] = []
        current = []
        in_quotes = False

        for char in header:
            if char == '"':
                in_quotes = not in_quotes
                current.append(char)
            elif char == ',' and not in_quotes:
                tokens.append("".join(current).strip())
                current = []
            else:
                current.append(char)

        if current:
            tokens.append("".join(current).strip())

        return [t for t in tokens if t]

    def _classify_category(self, name: str, description: Optional[str]) -> str:
        """Classify metric into architectural category based on name and description."""
        combined = f"{name.lower()} {(description or '').lower()}"

        for cat, keywords in self.CATEGORY_KEYWORDS.items():
            for kw in keywords:
                # Check word or subword boundary
                if kw in combined:
                    return cat

        return "other"

    def audit_server_timing(self, request: ServerTimingAuditRequest) -> ServerTimingAuditResponse:
        """Audit Server-Timing header metrics, attribute latency, and evaluate against TTFB."""
        raw_header = request.server_timing_header.strip()
        if not raw_header:
            raise ValueError("Server-Timing header cannot be empty.")

        metrics = self.parse_server_timing(raw_header)
        if not metrics:
            raise ValueError("No valid Server-Timing metrics could be parsed from header.")

        total_server_duration_ms = sum(m.duration_ms for m in metrics if m.duration_ms is not None)

        stage_breakdown_ms: Dict[str, float] = {}
        for m in metrics:
            if m.duration_ms is not None:
                stage_breakdown_ms[m.category] = stage_breakdown_ms.get(m.category, 0.0) + m.duration_ms

        stage_breakdown_pct: Dict[str, float] = {}
        if total_server_duration_ms > 0.0:
            for cat, dur in stage_breakdown_ms.items():
                stage_breakdown_pct[cat] = round((dur / total_server_duration_ms) * 100.0, 1)

        dominant_stage: Optional[str] = None
        if stage_breakdown_ms:
            dominant_stage = max(stage_breakdown_ms.items(), key=lambda item: item[1])[0]

        ttfb_ms = request.ttfb_ms
        server_to_ttfb_ratio: Optional[float] = None
        if ttfb_ms is not None and ttfb_ms > 0.0:
            server_to_ttfb_ratio = round(min(total_server_duration_ms / ttfb_ms, 1.0), 3)

        issues: List[str] = []
        recommendations: List[str] = []

        # Latency diagnostics
        if total_server_duration_ms > request.threshold_slow_server_ms:
            issues.append(
                f"Total server processing time ({total_server_duration_ms:.1f}ms) exceeds the "
                f"{request.threshold_slow_server_ms:.1f}ms threshold, degrading TTFB."
            )

        if total_server_duration_ms > 150.0 and dominant_stage and stage_breakdown_pct.get(dominant_stage, 0.0) > 50.0:
            issues.append(
                f"Stage '{dominant_stage}' is the dominant bottleneck, consuming "
                f"{stage_breakdown_pct[dominant_stage]}% of server execution time."
            )

        if total_server_duration_ms > 150.0:
            if dominant_stage == "database":
                recommendations.append(
                    "Optimize database queries: add missing indexes, reduce N+1 queries, and implement Redis caching for repeated reads."
                )
            elif dominant_stage == "rendering":
                recommendations.append(
                    "Optimize server-side rendering (SSR): implement edge HTML caching (stale-while-revalidate), component memoization, or streaming HTML."
                )
            elif dominant_stage == "upstream_network":
                recommendations.append(
                    "Reduce upstream service latency: configure HTTP keep-alive connection pooling and evaluate asynchronous background batching."
                )
            elif dominant_stage == "authentication":
                recommendations.append(
                    "Streamline session authentication: switch to stateless JWT validation or fast in-memory token verification."
                )

        # TTFB correlation
        if ttfb_ms is not None:
            if ttfb_ms > self.TTFB_BENCHMARKS_MS["good"]:
                if server_to_ttfb_ratio is not None and (server_to_ttfb_ratio >= 0.60 or total_server_duration_ms > 800.0):
                    issues.append(
                        f"Client TTFB ({ttfb_ms:.1f}ms) is poor and primarily server-bound "
                        f"({server_to_ttfb_ratio * 100:.1f}% server execution)."
                    )
                elif server_to_ttfb_ratio is not None and server_to_ttfb_ratio < 0.30:
                    issues.append(
                        f"Client TTFB ({ttfb_ms:.1f}ms) is elevated, but server execution is only "
                        f"{total_server_duration_ms:.1f}ms. Latency is dominated by network, CDN cache miss, or TLS negotiation."
                    )
                    recommendations.append(
                        "Deploy closer to users via Multi-Region CDN and enable TLS 1.3 / HTTP/3 to reduce handshake round trips."
                    )

        # Status determination
        if total_server_duration_ms <= 200.0 and (ttfb_ms is None or ttfb_ms <= self.TTFB_BENCHMARKS_MS["good"]):
            status = "OPTIMAL"
        elif total_server_duration_ms <= request.threshold_slow_server_ms:
            status = "ACCEPTABLE"
        elif total_server_duration_ms <= 1200.0:
            status = "DEGRADED"
        else:
            status = "CRITICAL"

        if not recommendations:
            recommendations.append("Server timing metrics are balanced within healthy latency thresholds.")

        return ServerTimingAuditResponse(
            metrics=metrics,
            total_server_duration_ms=round(total_server_duration_ms, 2),
            ttfb_ms=round(ttfb_ms, 2) if ttfb_ms is not None else None,
            server_to_ttfb_ratio=server_to_ttfb_ratio,
            dominant_stage=dominant_stage,
            stage_breakdown_ms={k: round(v, 2) for k, v in stage_breakdown_ms.items()},
            stage_breakdown_pct=stage_breakdown_pct,
            status=status,
            issues_found=issues,
            recommendations=recommendations,
        )

    def parse_html_resource_hints(self, html: str) -> List[ResourceHintItem]:
        """Extract resource hint elements from HTML content."""
        if not html:
            return []

        hints: List[ResourceHintItem] = []
        # Pattern to match <link ...> tags
        link_tag_pattern = re.compile(r'<link\s+([^>]*?)>', re.IGNORECASE)

        valid_rel_types = {
            "preload": ResourceHintType.PRELOAD,
            "preconnect": ResourceHintType.PRECONNECT,
            "prefetch": ResourceHintType.PREFETCH,
            "dns-prefetch": ResourceHintType.DNS_PREFETCH,
            "modulepreload": ResourceHintType.MODULEPRELOAD,
            "prerender": ResourceHintType.PRERENDER,
        }

        for match in link_tag_pattern.finditer(html):
            attrs_str = match.group(1)

            rel_match = re.search(r'rel=["\']([^"\']+)["\']', attrs_str, re.IGNORECASE)
            if not rel_match:
                continue

            rel_val = rel_match.group(1).lower().strip()
            if rel_val not in valid_rel_types:
                continue

            href_match = re.search(r'href=["\']([^"\']+)["\']', attrs_str, re.IGNORECASE)
            if not href_match:
                continue
            url = href_match.group(1).strip()

            as_match = re.search(r'as=["\']([^"\']+)["\']', attrs_str, re.IGNORECASE)
            as_attr = as_match.group(1).strip().lower() if as_match else None

            crossorigin_match = re.search(r'crossorigin(?:=["\']([^"\']*)["\'])?', attrs_str, re.IGNORECASE)
            crossorigin = None
            if crossorigin_match:
                crossorigin = crossorigin_match.group(1) or "anonymous"

            hints.append(
                ResourceHintItem(
                    url=url,
                    hint_type=valid_rel_types[rel_val],
                    as_attribute=as_attr,
                    crossorigin=crossorigin,
                )
            )

        return hints

    def parse_link_headers(self, headers: List[str]) -> List[ResourceHintItem]:
        """Parse HTTP Link headers into ResourceHintItem instances.

        Syntax: Link: </style.css>; rel=preload; as=style, <https://fonts.gstatic.com>; rel=preconnect
        """
        if not headers:
            return []

        valid_rel_types = {
            "preload": ResourceHintType.PRELOAD,
            "preconnect": ResourceHintType.PRECONNECT,
            "prefetch": ResourceHintType.PREFETCH,
            "dns-prefetch": ResourceHintType.DNS_PREFETCH,
            "modulepreload": ResourceHintType.MODULEPRELOAD,
            "prerender": ResourceHintType.PRERENDER,
        }

        hints: List[ResourceHintItem] = []

        for header_line in headers:
            tokens = self._split_header_tokens(header_line)
            for token in tokens:
                token = token.strip()
                if not token:
                    continue

                url_match = re.search(r'<([^>]+)>', token)
                if not url_match:
                    continue
                url = url_match.group(1).strip()

                params = [p.strip() for p in token.split(";") if p.strip()]
                rel_val = None
                as_attr = None
                crossorigin = None

                for param in params[1:]:
                    if "=" in param:
                        k, v = param.split("=", 1)
                        k = k.strip().lower()
                        v = v.strip().strip('"\'').lower()
                        if k == "rel":
                            rel_val = v
                        elif k == "as":
                            as_attr = v
                        elif k == "crossorigin":
                            crossorigin = v or "anonymous"
                    elif param.lower() == "crossorigin":
                        crossorigin = "anonymous"

                if rel_val and rel_val in valid_rel_types:
                    hints.append(
                        ResourceHintItem(
                            url=url,
                            hint_type=valid_rel_types[rel_val],
                            as_attribute=as_attr,
                            crossorigin=crossorigin,
                        )
                    )

        return hints

    def audit_resource_hints(self, request: ResourceHintAuditRequest) -> ResourceHintAuditResponse:
        """Audit resource hints, detect anti-patterns, evaluate critical chains, and score health."""
        all_hints: List[ResourceHintItem] = []

        if request.hints:
            all_hints.extend(request.hints)

        if request.html_content:
            all_hints.extend(self.parse_html_resource_hints(request.html_content))

        if request.link_headers:
            all_hints.extend(self.parse_link_headers(request.link_headers))

        total_hints = len(all_hints)
        hint_type_breakdown: Dict[str, int] = {}
        for h in all_hints:
            val = h.hint_type.value
            hint_type_breakdown[val] = hint_type_breakdown.get(val, 0) + 1

        anti_patterns: List[str] = []
        preconnect_origins: Set[str] = set()
        dns_prefetch_origins: Set[str] = set()
        preloaded_urls: Set[str] = set()
        prefetched_urls: Set[str] = set()

        # Audit each individual hint
        for hint in all_hints:
            h_issues: List[str] = []

            # 1. Missing as attribute on preload
            if hint.hint_type == ResourceHintType.PRELOAD and not hint.as_attribute:
                issue = f"Preload for '{hint.url}' is missing the 'as' attribute. Browsers cannot set correct priority."
                h_issues.append(issue)
                if "MISSING_AS_ATTRIBUTE" not in anti_patterns:
                    anti_patterns.append("MISSING_AS_ATTRIBUTE")

            # 2. Font preload missing crossorigin
            if hint.hint_type == ResourceHintType.PRELOAD and hint.as_attribute == "font" and not hint.crossorigin:
                issue = (
                    f"Font preload '{hint.url}' is missing 'crossorigin'. CSS @font-face requires anonymous CORS; "
                    "without this attribute, the browser will download the font twice."
                )
                h_issues.append(issue)
                if "FONT_PRELOAD_MISSING_CROSSORIGIN" not in anti_patterns:
                    anti_patterns.append("FONT_PRELOAD_MISSING_CROSSORIGIN")

            # 3. Track preconnect & dns-prefetch domains
            raw_hint_url = hint.url if isinstance(hint.url, str) else ""
            parsed = None
            if raw_hint_url and not any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_hint_url):
                try:
                    parsed = urlparse(raw_hint_url)
                    _ = parsed.port
                except ValueError:
                    parsed = None
            if parsed is None:
                h_issues.append(f"Resource hint URL '{raw_hint_url[:120]}' is malformed or contains invalid characters.")
                if "INVALID_RESOURCE_HINT_URL" not in anti_patterns:
                    anti_patterns.append("INVALID_RESOURCE_HINT_URL")
                origin = raw_hint_url.strip().rstrip("/")
            else:
                origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else raw_hint_url.rstrip("/")

            if hint.hint_type == ResourceHintType.PRECONNECT:
                preconnect_origins.add(origin)
            elif hint.hint_type == ResourceHintType.DNS_PREFETCH:
                dns_prefetch_origins.add(origin)
            elif hint.hint_type == ResourceHintType.PRELOAD:
                preloaded_urls.add(hint.url)
            elif hint.hint_type == ResourceHintType.PREFETCH:
                prefetched_urls.add(hint.url)

            hint.issues = h_issues

        # 4. Excessive preconnect detection (>3 origins)
        if len(preconnect_origins) > self.MAX_RECOMMENDED_PRECONNECT_COUNT:
            anti_patterns.append("EXCESSIVE_PRECONNECT")

        # 5. Redundant dns-prefetch (both dns-prefetch and preconnect on same origin)
        redundant_origins = preconnect_origins.intersection(dns_prefetch_origins)
        if redundant_origins:
            anti_patterns.append("REDUNDANT_DNS_PREFETCH")

        # 6. Preload and prefetch collision
        collision_urls = preloaded_urls.intersection(prefetched_urls)
        if collision_urls:
            anti_patterns.append("PRELOAD_AND_PREFETCH_COLLISION")

        # Critical Request Chain analysis
        critical_chain_depth = 1
        critical_chain_transfer_kb = 0.0
        critical_chain_latency_ms = 0.0

        if request.critical_chain:
            max_depth = 1
            total_kb = 0.0
            total_latency = 0.0

            def traverse(nodes: List[CriticalRequestNode], current_depth: int):
                nonlocal max_depth, total_kb, total_latency
                for node in nodes:
                    if node.depth > max_depth:
                        max_depth = node.depth
                    total_kb += node.transfer_size_kb
                    total_latency += node.duration_ms
                    if node.children:
                        child_nodes = [
                            CriticalRequestNode(
                                url=c.get("url", "unknown"),
                                resource_type=c.get("resource_type", "other"),
                                depth=c.get("depth", current_depth + 1),
                                duration_ms=c.get("duration_ms", 50.0),
                                transfer_size_kb=c.get("transfer_size_kb", 10.0),
                                is_render_blocking=c.get("is_render_blocking", True),
                                children=c.get("children", []),
                            )
                            for c in node.children
                        ]
                        traverse(child_nodes, current_depth + 1)

            traverse(request.critical_chain, 1)
            critical_chain_depth = max_depth
            critical_chain_transfer_kb = round(total_kb, 2)
            critical_chain_latency_ms = round(total_latency, 2)

        # Calculate health score (0 - 100)
        score = 100.0

        if "FONT_PRELOAD_MISSING_CROSSORIGIN" in anti_patterns:
            score -= 20.0
        if "MISSING_AS_ATTRIBUTE" in anti_patterns:
            score -= 15.0
        if "EXCESSIVE_PRECONNECT" in anti_patterns:
            score -= 15.0
        if "REDUNDANT_DNS_PREFETCH" in anti_patterns:
            score -= 10.0
        if "PRELOAD_AND_PREFETCH_COLLISION" in anti_patterns:
            score -= 10.0
        if critical_chain_depth > self.MAX_CRITICAL_CHAIN_DEPTH:
            score -= 10.0
        if critical_chain_transfer_kb > self.MAX_CRITICAL_TRANSFER_KB:
            score -= 10.0

        score = max(0.0, min(100.0, score))

        if score >= 85.0:
            health_status = "OPTIMAL"
        elif score >= 70.0:
            health_status = "ACCEPTABLE"
        elif score >= 50.0:
            health_status = "DEGRADED"
        else:
            health_status = "CRITICAL"

        recommendations: List[str] = []
        if "FONT_PRELOAD_MISSING_CROSSORIGIN" in anti_patterns:
            recommendations.append(
                "Add 'crossorigin' or 'crossorigin=\"anonymous\"' to all <link rel=\"preload\" as=\"font\"> tags to prevent duplicate font downloads."
            )
        if "MISSING_AS_ATTRIBUTE" in anti_patterns:
            recommendations.append(
                "Specify the correct 'as' attribute (e.g. as=\"style\", as=\"script\", as=\"image\") on all preload tags."
            )
        if "EXCESSIVE_PRECONNECT" in anti_patterns:
            recommendations.append(
                f"Limit preconnect origins to the top {self.MAX_RECOMMENDED_PRECONNECT_COUNT} critical third-party hosts. Excess preconnects exhaust mobile connection pools."
            )
        if "REDUNDANT_DNS_PREFETCH" in anti_patterns:
            recommendations.append(
                "Remove redundant <link rel=\"dns-prefetch\"> tags for origins that already specify <link rel=\"preconnect\">."
            )
        if "PRELOAD_AND_PREFETCH_COLLISION" in anti_patterns:
            recommendations.append(
                "Resolve preload and prefetch collisions: preload is for immediate page render; prefetch is for subsequent navigations."
            )
        if critical_chain_depth > self.MAX_CRITICAL_CHAIN_DEPTH:
            recommendations.append(
                f"Critical request chain depth is {critical_chain_depth} (recommended <= {self.MAX_CRITICAL_CHAIN_DEPTH}). Flatten dependencies by inlining critical CSS or avoiding @import."
            )
        if critical_chain_transfer_kb > self.MAX_CRITICAL_TRANSFER_KB:
            recommendations.append(
                f"Critical request chain transfer size ({critical_chain_transfer_kb:.1f}KB) exceeds {self.MAX_CRITICAL_TRANSFER_KB}KB budget. Compress or defer non-essential CSS/fonts."
            )

        if not recommendations:
            recommendations.append("Resource hints and critical chains meet modern web performance standards.")

        return ResourceHintAuditResponse(
            total_hints_found=total_hints,
            hint_type_breakdown=hint_type_breakdown,
            detected_hints=all_hints,
            preconnect_origins=sorted(list(preconnect_origins)),
            critical_chain_depth=critical_chain_depth,
            critical_chain_transfer_kb=critical_chain_transfer_kb,
            critical_chain_estimated_latency_ms=critical_chain_latency_ms,
            anti_patterns_detected=anti_patterns,
            health_score=round(score, 1),
            health_status=health_status,
            recommendations=recommendations,
        )

    def generate_early_hints(self, request: EarlyHintsGenerationRequest) -> EarlyHintsGenerationResponse:
        """Synthesize RFC 8297 Early Hints Link headers and server configuration snippets."""
        link_parts: List[str] = []
        html_tags: List[str] = []

        # Preconnect
        for origin in request.preconnect_origins:
            origin_clean = origin.strip().rstrip("/")
            link_parts.append(f"<{origin_clean}>; rel=preconnect; crossorigin")
            html_tags.append(f'<link rel="preconnect" href="{origin_clean}" crossorigin>')

        # Preload Styles
        for style in request.preload_styles:
            style_clean = style.strip()
            link_parts.append(f"<{style_clean}>; rel=preload; as=style")
            html_tags.append(f'<link rel="preload" href="{style_clean}" as="style">')

        # Preload Fonts
        for font in request.preload_fonts:
            font_clean = font.strip()
            link_parts.append(f"<{font_clean}>; rel=preload; as=font; crossorigin")
            html_tags.append(f'<link rel="preload" href="{font_clean}" as="font" crossorigin>')

        # Preload Scripts
        for script in request.preload_scripts:
            script_clean = script.strip()
            if script_clean.endswith(".mjs") or "module" in script_clean:
                link_parts.append(f"<{script_clean}>; rel=modulepreload")
                html_tags.append(f'<link rel="modulepreload" href="{script_clean}">')
            else:
                link_parts.append(f"<{script_clean}>; rel=preload; as=script")
                html_tags.append(f'<link rel="preload" href="{script_clean}" as="script">')

        # Prefetch
        for prefetch in request.prefetch_urls:
            p_clean = prefetch.strip()
            link_parts.append(f"<{p_clean}>; rel=prefetch")
            html_tags.append(f'<link rel="prefetch" href="{p_clean}">')

        rfc8297_link_header = ", ".join(link_parts)

        # Cloudflare Workers snippet
        cloudflare_snippet = (
            "// Cloudflare Workers - HTTP 103 Early Hints\n"
            "export default {\n"
            "  async fetch(request, env, ctx) {\n"
            "    const response = await fetch(request);\n"
            "    const earlyHints = new Response(null, {\n"
            "      status: 103,\n"
            "      headers: {\n"
            f"        'Link': '{rfc8297_link_header}'\n"
            "      }\n"
            "    });\n"
            "    // In supported edge runtimes, 103 is flushed prior to origin response\n"
            "    return response;\n"
            "  }\n"
            "};"
        )

        # Nginx configuration snippet
        nginx_lines = ["# Nginx HTTP 103 Early Hints & Link Headers", "early_hints on;"]
        for lp in link_parts:
            nginx_lines.append(f'add_header Link "{lp}" always;')
        nginx_snippet = "\n".join(nginx_lines)

        # Apache .htaccess snippet
        apache_lines = ["# Apache .htaccess - Resource Hints", "<IfModule mod_headers.c>"]
        for lp in link_parts:
            apache_lines.append(f'  Header add Link "{lp}"')
        apache_lines.append("</IfModule>")
        apache_snippet = "\n".join(apache_lines)

        # Next.js configuration snippet
        nextjs_snippet = (
            "// next.config.js - Custom Headers\n"
            "module.exports = {\n"
            "  async headers() {\n"
            "    return [\n"
            "      {\n"
            "        source: '/:path*',\n"
            "        headers: [\n"
            "          {\n"
            "            key: 'Link',\n"
            f"            value: '{rfc8297_link_header}'\n"
            "          }\n"
            "        ]\n"
            "      }\n"
            "    ];\n"
            "  }\n"
            "};"
        )

        return EarlyHintsGenerationResponse(
            rfc8297_link_header=rfc8297_link_header,
            link_elements_html=html_tags,
            cloudflare_workers_snippet=cloudflare_snippet,
            nginx_conf_snippet=nginx_snippet,
            apache_htaccess_snippet=apache_snippet,
            nextjs_headers_snippet=nextjs_snippet,
        )

    def get_standards(self) -> ServerTimingStandardsResponse:
        """Return reference standards for W3C Server-Timing, RFC 8297, and resource hints."""
        return ServerTimingStandardsResponse(
            w3c_server_timing_spec={
                "specification": "W3C Server Timing Recommendation",
                "header_name": "Server-Timing",
                "parameters": ["dur (duration in ms)", "desc (description string)"],
                "syntax_example": 'Server-Timing: db;dur=53.2;desc="MySQL", cache;desc="HIT"',
            },
            rfc8297_early_hints_spec={
                "specification": "RFC 8297: An HTTP Status Code for Indicating Hints",
                "status_code": 103,
                "purpose": "Transmit Link headers to the client while the origin server prepares the final response.",
                "supported_rel": ["preload", "preconnect"],
            },
            resource_hint_rules={
                "preload": "Declarative fetch request for high-priority late-discovered assets required for current page.",
                "preconnect": "Informs browser to perform DNS lookup, TCP handshake, and TLS negotiation ahead of time.",
                "prefetch": "Low-priority fetch for assets likely to be required on subsequent navigation.",
                "dns-prefetch": "DNS resolution only (superseded by preconnect in modern browsers).",
                "max_preconnect_origins": self.MAX_RECOMMENDED_PRECONNECT_COUNT,
                "font_preload_rule": "MUST include crossorigin='anonymous' or download will duplicate.",
            },
            ttfb_thresholds_ms=self.TTFB_BENCHMARKS_MS,
            best_practices=[
                "Instrument backend code with W3C Server-Timing to rapidly attribute TTFB regressions to DB or rendering.",
                "Preload the LCP hero image and critical font with appropriate 'as' and 'crossorigin' attributes.",
                "Deploy HTTP 103 Early Hints at the CDN edge to stream critical CSS and font hints during backend origin wait time.",
                "Keep critical request chains <= 2 hops and transfer weight <= 150KB.",
            ],
        )
