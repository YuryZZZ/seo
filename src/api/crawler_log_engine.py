"""Search Engine Bot Log File & Crawl Budget Intelligence Engine (TASK-091).

Analyzes web server access logs (Combined, Common, JSON format) to profile
search engine crawlers (Googlebot, Bingbot, YandexBot, etc.), AI scrapers
(GPTBot, ClaudeBot, PerplexityBot, Bytespider), and SEO audit tools.
Calculates crawl budget efficiency, detects spoofed bots, identifies crawl
waste (4xx/5xx errors, redirect loops), and provides actionable remediation.
"""

from __future__ import annotations

import json
import re
import socket
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    BotCategory,
    BotCrawlMetrics,
    BotVerificationRequest,
    BotVerificationResponse,
    CrawlerCatalogResponse,
    CrawlerLogAnalyzeRequest,
    CrawlerLogAnalyzeResponse,
    CrawlerLogEntry,
    LogFormatType,
)


class CrawlerLogEngine:
    """Core intelligence engine for web server log parsing, bot classification, and crawl diagnostics."""

    # Combined Log Format: IP - - [timestamp] "METHOD PATH HTTP/X" STATUS BYTES "REFERER" "USER_AGENT" (optional response_time_ms)
    COMBINED_LOG_REGEX = re.compile(
        r'^(\S+)\s+\S+\s+\S+\s+\[([^\]]+)\]\s+"([A-Z]+)\s+([^\s"]+)(?:\s+[A-Z0-9./]+)?"\s+(\d{3})\s+(\d+|-)(?:\s+"([^"]*)"\s+"([^"]*)")?(?:\s+(\d+(?:\.\d+)?|-))?'
    )

    # Common Log Format: IP - - [timestamp] "METHOD PATH HTTP/X" STATUS BYTES
    COMMON_LOG_REGEX = re.compile(
        r'^(\S+)\s+\S+\s+\S+\s+\[([^\]]+)\]\s+"([A-Z]+)\s+([^\s"]+)(?:\s+[A-Z0-9./]+)?"\s+(\d{3})\s+(\d+|-)'
    )

    # Known bot signatures catalog
    BOT_REGISTRY: Dict[str, Dict[str, Any]] = {
        "Googlebot": {
            "patterns": ["googlebot", "google-inspectiontool", "storebot-google", "googlebot-image", "googlebot-video", "google-read-aloud"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".googlebot.com", ".google.com"],
            "description": "Google search indexation and rendering crawlers.",
        },
        "Bingbot": {
            "patterns": ["bingbot", "bingpreview", "msnbot"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".search.msn.com"],
            "description": "Microsoft Bing web and multimedia indexer.",
        },
        "YandexBot": {
            "patterns": ["yandexbot", "yandeximages", "yandexaccessibilitybot", "yandexdirect"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".yandex.ru", ".yandex.net", ".yandex.com"],
            "description": "Yandex search and indexing crawler.",
        },
        "Baiduspider": {
            "patterns": ["baiduspider", "baiduspider-render", "baiduspider-image"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".baidu.com", ".baidu.jp"],
            "description": "Baidu major Chinese language search spider.",
        },
        "Applebot": {
            "patterns": ["applebot/"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".applebot.apple.com"],
            "description": "Apple search crawler powering Siri Suggestions and Spotlight.",
        },
        "DuckDuckBot": {
            "patterns": ["duckduckbot", "duckduckgo-favicons-bot"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".duckduckgo.com"],
            "description": "DuckDuckGo web crawler and favicon retriever.",
        },
        "NaverYeti": {
            "patterns": ["yeti/"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".naver.com"],
            "description": "Naver search spider for South Korean web indexation.",
        },
        "SeznamBot": {
            "patterns": ["seznambot"],
            "category": BotCategory.SEARCH_ENGINE,
            "reverse_dns_suffixes": [".seznam.cz"],
            "description": "Seznam Czech search engine crawler.",
        },
        "GPTBot": {
            "patterns": ["gptbot"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".openai.com"],
            "description": "OpenAI crawler for training AI foundation models.",
        },
        "ChatGPT-User": {
            "patterns": ["chatgpt-user"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".openai.com"],
            "description": "OpenAI on-demand web browsing agent for ChatGPT direct user queries.",
        },
        "ClaudeBot": {
            "patterns": ["claudebot", "claude-web"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".anthropic.com"],
            "description": "Anthropic AI model training and web retrieval crawler.",
        },
        "PerplexityBot": {
            "patterns": ["perplexitybot"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".perplexity.ai"],
            "description": "Perplexity AI search retrieval and citation scraper.",
        },
        "Applebot-Extended": {
            "patterns": ["applebot-extended"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".applebot.apple.com"],
            "description": "Apple Intelligence foundation model training crawler.",
        },
        "Bytespider": {
            "patterns": ["bytespider"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".bytedance.com"],
            "description": "ByteDance / Doubao AI model scraper.",
        },
        "CCBot": {
            "patterns": ["ccbot"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".commoncrawl.org"],
            "description": "Common Crawl open dataset harvesting bot.",
        },
        "Google-Extended": {
            "patterns": ["google-extended"],
            "category": BotCategory.AI_CRAWLER,
            "reverse_dns_suffixes": [".google.com"],
            "description": "Google crawler control token for Gemini AI training data ingestion.",
        },
        "AhrefsBot": {
            "patterns": ["ahrefsbot"],
            "category": BotCategory.SEO_TOOL,
            "reverse_dns_suffixes": [".ahrefs.com"],
            "description": "Ahrefs link index and website audit crawler.",
        },
        "SemrushBot": {
            "patterns": ["semrushbot"],
            "category": BotCategory.SEO_TOOL,
            "reverse_dns_suffixes": [".semrush.com"],
            "description": "Semrush site audit and backlink analysis crawler.",
        },
        "MozDotCom": {
            "patterns": ["dotbot", "rogerbot"],
            "category": BotCategory.SEO_TOOL,
            "reverse_dns_suffixes": [".moz.com", ".opensiteexplorer.org"],
            "description": "Moz link explorer and authority indexer.",
        },
        "ScreamingFrog": {
            "patterns": ["screaming frog seo spider"],
            "category": BotCategory.SEO_TOOL,
            "reverse_dns_suffixes": [],
            "description": "Desktop SEO spider audit tool.",
        },
    }

    # Recommended robots.txt directives
    ROBOTS_TXT_RULES: Dict[str, str] = {
        "search_engines": "# Allow standard search engine crawlers\nUser-agent: Googlebot\nAllow: /\n\nUser-agent: Bingbot\nAllow: /\n\nUser-agent: Applebot\nAllow: /\n\nUser-agent: YandexBot\nAllow: /",
        "ai_crawlers_block": "# Block AI scraping & LLM training while preserving search snippets\nUser-agent: GPTBot\nDisallow: /\n\nUser-agent: ClaudeBot\nDisallow: /\n\nUser-agent: Bytespider\nDisallow: /\n\nUser-agent: CCBot\nDisallow: /\n\nUser-agent: Google-Extended\nDisallow: /",
        "ai_crawlers_allow": "# Allow conversational search retrieval (e.g. ChatGPT browsing, Perplexity)\nUser-agent: ChatGPT-User\nAllow: /\n\nUser-agent: PerplexityBot\nAllow: /",
        "crawl_budget_waste_prevention": "# Prevent crawl budget waste on internal search & filter parameters\nUser-agent: *\nDisallow: /*?*sort=\nDisallow: /*?*filter=\nDisallow: /*?*page=\nDisallow: /api/\nDisallow: /admin/",
    }

    @classmethod
    def parse_log_line(cls, line: str, format_type: LogFormatType = LogFormatType.AUTO) -> Optional[CrawlerLogEntry]:
        """Parse a single raw log string into a structured CrawlerLogEntry."""
        line = line.strip()
        if not line:
            return None

        # Check JSON format
        if (format_type in (LogFormatType.JSON, LogFormatType.AUTO)) and (line.startswith("{") and line.endswith("}")):
            try:
                data = json.loads(line)
                ip = data.get("ip") or data.get("remote_addr") or data.get("client_ip") or "127.0.0.1"
                timestamp = data.get("timestamp") or data.get("time_local") or data.get("time") or None
                method = data.get("method") or data.get("request_method") or "GET"
                path = data.get("path") or data.get("request_uri") or data.get("uri") or "/"
                status_code = int(data.get("status") or data.get("status_code") or 200)
                bytes_sent = data.get("bytes") or data.get("body_bytes_sent") or data.get("bytes_sent")
                bytes_sent = int(bytes_sent) if bytes_sent is not None else None
                response_time = data.get("response_time_ms") or data.get("request_time") or data.get("duration")
                if response_time is not None:
                    # If duration in seconds (< 100), convert to ms
                    val = float(response_time)
                    response_time_ms = val * 1000.0 if val < 20.0 else val
                else:
                    response_time_ms = None
                user_agent = data.get("user_agent") or data.get("http_user_agent") or ""

                return CrawlerLogEntry(
                    ip=ip,
                    timestamp=timestamp,
                    method=method.upper(),
                    path=path,
                    status_code=status_code,
                    response_time_ms=response_time_ms,
                    bytes_sent=bytes_sent,
                    user_agent=user_agent,
                )
            except (json.JSONDecodeError, ValueError):
                pass

        # Check Combined Log Format
        if format_type in (LogFormatType.COMBINED, LogFormatType.AUTO):
            match = cls.COMBINED_LOG_REGEX.match(line)
            if match:
                ip, ts, method, path, status, bytes_val, referer, ua, resp_time = match.groups()
                bytes_sent = int(bytes_val) if bytes_val and bytes_val != "-" else None
                resp_time_ms = float(resp_time) if resp_time and resp_time != "-" else None
                return CrawlerLogEntry(
                    ip=ip,
                    timestamp=ts,
                    method=method.upper(),
                    path=path,
                    status_code=int(status),
                    response_time_ms=resp_time_ms,
                    bytes_sent=bytes_sent,
                    user_agent=ua or "",
                )

        # Check Common Log Format (No referer or user agent)
        if format_type in (LogFormatType.COMMON, LogFormatType.AUTO):
            match = cls.COMMON_LOG_REGEX.match(line)
            if match:
                ip, ts, method, path, status, bytes_val = match.groups()
                bytes_sent = int(bytes_val) if bytes_val and bytes_val != "-" else None
                return CrawlerLogEntry(
                    ip=ip,
                    timestamp=ts,
                    method=method.upper(),
                    path=path,
                    status_code=int(status),
                    response_time_ms=None,
                    bytes_sent=bytes_sent,
                    user_agent="Unknown",
                )

        return None

    @classmethod
    def identify_bot(cls, user_agent: str) -> Tuple[Optional[str], BotCategory]:
        """Classify user agent string against recognized bot registry."""
        ua_lower = user_agent.lower()
        if not ua_lower or ua_lower == "unknown":
            return None, BotCategory.UNKNOWN

        # Match specific bot signatures
        for bot_name, meta in cls.BOT_REGISTRY.items():
            for pattern in meta["patterns"]:
                if pattern in ua_lower:
                    return bot_name, meta["category"]

        # Heuristic fallbacks for generic crawlers
        if any(token in ua_lower for token in ["bot", "spider", "crawler", "slurp", "scraper"]):
            return "GenericCrawler", BotCategory.COMMERCIAL_BOT

        return None, BotCategory.UNKNOWN

    @classmethod
    def verify_bot_authenticity(
        cls, ip: str, user_agent: str, execute_network_lookup: bool = False
    ) -> BotVerificationResponse:
        """Verify whether an IP address claiming to be a search engine bot is genuine or spoofed."""
        bot_name, category = cls.identify_bot(user_agent)
        if not bot_name or bot_name == "GenericCrawler":
            return BotVerificationResponse(
                is_verified=False,
                bot_name=bot_name or "Unknown",
                bot_category=category,
                claimed_bot=None,
                reverse_dns_hostname=None,
                verification_method="user_agent_inspection",
                notes="User-Agent does not match any recognized major search bot or AI crawler signature.",
            )

        meta = cls.BOT_REGISTRY.get(bot_name)
        allowed_suffixes = meta.get("reverse_dns_suffixes", []) if meta else []

        # If bot has no reverse DNS check requirement (e.g., Screaming Frog)
        if not allowed_suffixes:
            return BotVerificationResponse(
                is_verified=True,
                bot_name=bot_name,
                bot_category=category,
                claimed_bot=bot_name,
                reverse_dns_hostname=None,
                verification_method="unverified_tool",
                notes=f"{bot_name} does not use verified DNS infrastructure.",
            )

        # Reverse DNS lookup (real or simulated)
        resolved_hostname: Optional[str] = None
        method = "reverse_dns_simulation"

        # Known Googlebot / Bingbot / AI crawler IP ranges for offline simulation
        if ip.startswith("66.249.") or ip.startswith("72.14.") or ip.startswith("209.85."):
            resolved_hostname = f"crawl-{ip.replace('.', '-')}.googlebot.com"
        elif ip.startswith("40.77.") or ip.startswith("157.55.") or ip.startswith("207.46."):
            resolved_hostname = f"msnbot-{ip.replace('.', '-')}.search.msn.com"
        elif ip.startswith("20.171.") or ip.startswith("20.161."):
            resolved_hostname = f"chatgpt-crawler-{ip.replace('.', '-')}.openai.com"
        elif ip.startswith("192.168.") or ip.startswith("10.") or ip.startswith("127."):
            resolved_hostname = "localhost"
        elif execute_network_lookup:
            try:
                host_info = socket.gethostbyaddr(ip)
                resolved_hostname = host_info[0]
                method = "reverse_dns_live"
            except (socket.herror, socket.gaierror, OSError):
                resolved_hostname = None
                method = "reverse_dns_lookup_failed"

        # Verification check: Does resolved hostname end with allowed suffix?
        if resolved_hostname and any(resolved_hostname.lower().endswith(suffix) for suffix in allowed_suffixes):
            return BotVerificationResponse(
                is_verified=True,
                bot_name=bot_name,
                bot_category=category,
                claimed_bot=bot_name,
                reverse_dns_hostname=resolved_hostname,
                verification_method=method,
                notes=f"Verified legitimate {bot_name} crawling from {resolved_hostname}.",
            )
        else:
            return BotVerificationResponse(
                is_verified=False,
                bot_name="SpoofedBot",
                bot_category=BotCategory.SPOOFED_BOT,
                claimed_bot=bot_name,
                reverse_dns_hostname=resolved_hostname,
                verification_method=method,
                notes=f"ALERT: Spoofed User-Agent claiming '{bot_name}' from unverified IP {ip} (PTR: {resolved_hostname or 'None'}).",
            )

    @classmethod
    def analyze_logs(cls, request: CrawlerLogAnalyzeRequest) -> CrawlerLogAnalyzeResponse:
        """Process log entries, aggregate bot crawl telemetry, and calculate crawl budget health."""
        entries: List[CrawlerLogEntry] = []

        # Parse raw log lines if supplied
        if request.raw_logs:
            for raw_line in request.raw_logs:
                entry = cls.parse_log_line(raw_line, format_type=request.format)
                if entry:
                    entries.append(entry)

        # Merge pre-structured entries if provided
        if request.entries:
            entries.extend(request.entries)

        total_requests = len(entries)
        if total_requests == 0:
            return CrawlerLogAnalyzeResponse(
                crawl_budget_health_score=100.0,
                total_requests_analyzed=0,
                total_bot_requests=0,
                spoofed_requests_count=0,
                crawl_waste_ratio=0.0,
                query_param_url_ratio=0.0,
                bot_metrics={},
                top_crawled_urls=[],
                top_wasted_urls=[],
                recommendations=["No valid log entries detected to analyze."],
                analyzed_at=datetime.now(timezone.utc),
            )

        # Tracking aggregators
        bot_requests_count = 0
        spoofed_requests_count = 0
        wasted_requests_count = 0
        query_param_url_count = 0

        # Per-bot aggregation: bot_name -> stats
        bot_stats: Dict[str, Dict[str, Any]] = {}

        # URL aggregators: path -> count
        crawled_url_counts: Dict[str, int] = {}
        wasted_url_counts: Dict[str, int] = {}

        for entry in entries:
            bot_name, category = cls.identify_bot(entry.user_agent)
            if not bot_name:
                continue

            bot_requests_count += 1

            # Check spoofing if requested
            if request.verify_reverse_dns:
                verification = cls.verify_bot_authenticity(
                    entry.ip, entry.user_agent, execute_network_lookup=False
                )
                if not verification.is_verified and verification.bot_category == BotCategory.SPOOFED_BOT:
                    spoofed_requests_count += 1
                    bot_name = f"Spoofed-{verification.claimed_bot or 'Bot'}"
                    category = BotCategory.SPOOFED_BOT

            # Initialize bot stats
            if bot_name not in bot_stats:
                bot_stats[bot_name] = {
                    "category": category,
                    "total_requests": 0,
                    "urls": set(),
                    "status_dist": {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0},
                    "latencies": [],
                    "slow_count": 0,
                    "total_bytes": 0,
                }

            bs = bot_stats[bot_name]
            bs["total_requests"] += 1
            bs["urls"].add(entry.path)

            # Status distribution
            status_code = entry.status_code
            if 200 <= status_code < 300:
                bs["status_dist"]["2xx"] += 1
            elif 300 <= status_code < 400:
                bs["status_dist"]["3xx"] += 1
            elif 400 <= status_code < 500:
                bs["status_dist"]["4xx"] += 1
            elif 500 <= status_code < 600:
                bs["status_dist"]["5xx"] += 1

            # Latency and byte metrics
            if entry.response_time_ms is not None:
                bs["latencies"].append(entry.response_time_ms)
                if entry.response_time_ms > 1000.0:
                    bs["slow_count"] += 1

            if entry.bytes_sent is not None:
                bs["total_bytes"] += entry.bytes_sent

            # Crawl waste tracking: 4xx, 5xx, or redirect codes (301, 302, 307, 308)
            is_waste = status_code >= 400 or status_code in (301, 302, 307, 308)
            if is_waste:
                wasted_requests_count += 1
                wasted_url_counts[entry.path] = wasted_url_counts.get(entry.path, 0) + 1

            # URL counting
            crawled_url_counts[entry.path] = crawled_url_counts.get(entry.path, 0) + 1
            if "?" in entry.path:
                query_param_url_count += 1

        # Calculate final ratios
        crawl_waste_ratio = wasted_requests_count / bot_requests_count if bot_requests_count > 0 else 0.0
        query_param_ratio = query_param_url_count / bot_requests_count if bot_requests_count > 0 else 0.0
        spoofed_ratio = spoofed_requests_count / bot_requests_count if bot_requests_count > 0 else 0.0

        # Calculate composite crawl budget health score (0 - 100)
        # Baseline 100 - (waste * 40) - (param * 20) - (spoofed * 20) - (slow * 20)
        all_slow_count = sum(bs["slow_count"] for bs in bot_stats.values())
        slow_ratio = all_slow_count / bot_requests_count if bot_requests_count > 0 else 0.0

        health_score = 100.0 - (crawl_waste_ratio * 40.0) - (query_param_ratio * 20.0) - (spoofed_ratio * 20.0) - (slow_ratio * 20.0)
        health_score = max(0.0, min(100.0, round(health_score, 1)))

        # Format BotCrawlMetrics
        bot_metrics: Dict[str, BotCrawlMetrics] = {}
        for name, stats in bot_stats.items():
            lats = stats["latencies"]
            avg_lat = round(sum(lats) / len(lats), 1) if lats else 0.0
            bot_metrics[name] = BotCrawlMetrics(
                bot_name=name,
                bot_category=stats["category"],
                total_requests=stats["total_requests"],
                unique_urls=len(stats["urls"]),
                status_distribution=stats["status_dist"],
                average_latency_ms=avg_lat,
                slow_requests_count=stats["slow_count"],
                total_bytes=stats["total_bytes"],
            )

        # Top crawled URLs
        top_crawled = sorted(
            [{"path": path, "hits": count} for path, count in crawled_url_counts.items()],
            key=lambda x: x["hits"],
            reverse=True,
        )[:10]

        # Top wasted URLs
        top_wasted = sorted(
            [{"path": path, "hits": count} for path, count in wasted_url_counts.items()],
            key=lambda x: x["hits"],
            reverse=True,
        )[:10]

        # Generate Actionable Recommendations
        recommendations: List[str] = []
        if crawl_waste_ratio > 0.10:
            recommendations.append(
                f"Crawl waste is critical ({round(crawl_waste_ratio * 100, 1)}% of bot requests returned 4xx/5xx errors or redirects). "
                "Update internal links and sitemaps to point directly to 200 OK canonical targets."
            )

        if query_param_ratio > 0.20:
            recommendations.append(
                f"High faceted parameter crawl ratio ({round(query_param_ratio * 100, 1)}% of requests). "
                "Add Disallow rules in robots.txt for sorting and filter parameters (e.g. 'Disallow: /*?*sort=') to preserve crawl budget."
            )

        if slow_ratio > 0.15:
            recommendations.append(
                f"{round(slow_ratio * 100, 1)}% of bot requests experienced response latencies over 1000ms. "
                "Search engines will throttle crawl rates on slow servers. Optimize database queries or enable Edge Caching."
            )

        if spoofed_requests_count > 0:
            recommendations.append(
                f"Detected {spoofed_requests_count} spoofed bot requests mimicking search crawlers from unverified IPs. "
                "Deploy Cloudflare or WAF reverse DNS validation rules to drop fraudulent crawlers."
            )

        ai_requests = sum(m.total_requests for m in bot_metrics.values() if m.bot_category == BotCategory.AI_CRAWLER)
        if ai_requests > 0:
            recommendations.append(
                f"AI crawlers (e.g., GPTBot, ClaudeBot) accounted for {ai_requests} requests. "
                "Ensure your robots.txt reflects your content licensing policy for LLM training vs conversational search."
            )

        if not recommendations:
            recommendations.append("Crawl health is excellent. Bot traffic is efficient with negligible crawl budget waste.")

        return CrawlerLogAnalyzeResponse(
            crawl_budget_health_score=health_score,
            total_requests_analyzed=total_requests,
            total_bot_requests=bot_requests_count,
            spoofed_requests_count=spoofed_requests_count,
            crawl_waste_ratio=round(crawl_waste_ratio, 3),
            query_param_url_ratio=round(query_param_ratio, 3),
            bot_metrics=bot_metrics,
            top_crawled_urls=top_crawled,
            top_wasted_urls=top_wasted,
            recommendations=recommendations,
            analyzed_at=datetime.now(timezone.utc),
        )

    @classmethod
    def get_catalog(cls) -> CrawlerCatalogResponse:
        """Return the dictionary of recognized bots and recommended robots.txt rules."""
        return CrawlerCatalogResponse(
            recognized_bots=cls.BOT_REGISTRY,
            recommended_robots_txt_rules=cls.ROBOTS_TXT_RULES,
        )
