"""Edge / CDN Dynamic Prerendering & Anti-Cloaking Crawler Routing Engine.

Provides high-performance crawler User-Agent discrimination, edge routing resolution,
Google Anti-Cloaking DOM parity audits, and multi-platform Edge reverse proxy rule generators.
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from src.api.schemas import (
    BotDetectionRequest,
    BotDetectionResponse,
    CloakingRiskBand,
    CloakingViolation,
    ContentParityRequest,
    ContentParityResponse,
    CrawlerCategory,
    EdgePlatform,
    EdgePrerenderCatalogResponse,
    EdgeRuleGenerateRequest,
    EdgeRuleGenerateResponse,
    PrerenderAction,
    PrerenderDecisionRequest,
    PrerenderDecisionResponse,
)


class EdgePrerenderEngine:
    """Core engine for Edge Dynamic Prerendering, crawler routing, and anti-cloaking audits."""

    # Recognized bots directories
    SEARCH_ENGINE_BOTS: Dict[str, str] = {
        "googlebot": "Googlebot",
        "bingbot": "Bingbot",
        "yandex": "YandexBot",
        "baiduspider": "Baiduspider",
        "applebot": "Applebot",
        "duckduckbot": "DuckDuckBot",
        "sogou": "Sogou Spider",
        "seznambot": "SeznamBot",
        "yeti": "Naver Yeti",
    }

    AI_CRAWLERS: Dict[str, str] = {
        "gptbot": "GPTBot",
        "chatgpt-user": "ChatGPT-User",
        "claudebot": "ClaudeBot",
        "anthropic-ai": "Anthropic-AI",
        "perplexitybot": "PerplexityBot",
        "bytespider": "Bytespider",
        "ccbot": "CCBot",
        "google-extended": "Google-Extended",
        "cohere-ai": "Cohere-AI",
        "diffbot": "Diffbot",
    }

    SOCIAL_PREVIEW_BOTS: Dict[str, str] = {
        "telegrambot": "TelegramBot",
        "twitterbot": "Twitterbot",
        "facebookexternalhit": "Facebook External Hit",
        "linkedinbot": "LinkedInBot",
        "slackbot": "Slackbot",
        "whatsapp": "WhatsApp",
        "pinterest": "PinterestBot",
        "discordbot": "Discordbot",
        "skypeuripreview": "SkypeUriPreview",
    }

    SEO_AUDIT_BOTS: Dict[str, str] = {
        "ahrefsbot": "AhrefsBot",
        "semrushbot": "SemrushBot",
        "dotbot": "Moz DotBot",
        "rogerbot": "Moz RogerBot",
        "screaming frog": "Screaming Frog SEO Spider",
        "sitebulb": "Sitebulb",
        "deepcrawl": "Lumar / DeepCrawl",
        "oncrawl": "OnCrawl",
    }

    # Common browser tokens
    BROWSER_TOKENS: Set[str] = {
        "mozilla",
        "chrome",
        "safari",
        "firefox",
        "edge",
        "opera",
        "webkit",
        "gecko",
    }

    # Static asset file extensions bypassed at the edge
    STATIC_EXTENSIONS: Set[str] = {
        ".js", ".mjs", ".css", ".less", ".scss",
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg", ".ico", ".bmp", ".tiff",
        ".woff", ".woff2", ".ttf", ".eot", ".otf",
        ".mp4", ".webm", ".ogv", ".mp3", ".wav", ".flac", ".aac",
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".zip", ".tar", ".gz", ".rar", ".7z",
        ".xml", ".txt", ".json", ".map", ".csv",
    }

    @classmethod
    def detect_bot(cls, user_agent: str) -> BotDetectionResponse:
        """Classify incoming User-Agent string into crawler category."""
        if not user_agent or not user_agent.strip():
            return BotDetectionResponse(
                user_agent=user_agent or "",
                is_bot=False,
                bot_name=None,
                category=CrawlerCategory.UNKNOWN_BOT,
                should_prerender=False,
                confidence=0.1,
                details="Empty or missing User-Agent header",
            )

        ua_lower = user_agent.lower()

        # 1. Check Search Engine Spiders
        for token, name in cls.SEARCH_ENGINE_BOTS.items():
            if token in ua_lower:
                return BotDetectionResponse(
                    user_agent=user_agent,
                    is_bot=True,
                    bot_name=name,
                    category=CrawlerCategory.SEARCH_ENGINE,
                    should_prerender=True,
                    confidence=1.0,
                    details=f"Identified primary search engine spider: {name}",
                )

        # 2. Check AI Training and Retrieval Crawlers
        for token, name in cls.AI_CRAWLERS.items():
            if token in ua_lower:
                return BotDetectionResponse(
                    user_agent=user_agent,
                    is_bot=True,
                    bot_name=name,
                    category=CrawlerCategory.AI_CRAWLER,
                    should_prerender=True,
                    confidence=1.0,
                    details=f"Identified generative AI search/training crawler: {name}",
                )

        # 3. Check Social Media Rich Preview Crawlers
        for token, name in cls.SOCIAL_PREVIEW_BOTS.items():
            if token in ua_lower:
                return BotDetectionResponse(
                    user_agent=user_agent,
                    is_bot=True,
                    bot_name=name,
                    category=CrawlerCategory.SOCIAL_PREVIEW,
                    should_prerender=True,
                    confidence=1.0,
                    details=f"Identified social media rich preview crawler: {name}",
                )

        # 4. Check SEO Auditing Tools
        for token, name in cls.SEO_AUDIT_BOTS.items():
            if token in ua_lower:
                return BotDetectionResponse(
                    user_agent=user_agent,
                    is_bot=True,
                    bot_name=name,
                    category=CrawlerCategory.SEO_AUDIT,
                    should_prerender=True,
                    confidence=0.95,
                    details=f"Identified technical SEO auditing crawler: {name}",
                )

        # 5. Generic bot / crawler regex detection
        generic_bot_pattern = re.compile(r"\b(bot|crawl|spider|slurp|fetch|headless|phantomjs)\b", re.IGNORECASE)
        match = generic_bot_pattern.search(ua_lower)
        if match:
            matched_term = match.group(0)
            return BotDetectionResponse(
                user_agent=user_agent,
                is_bot=True,
                bot_name=f"GenericBot ({matched_term})",
                category=CrawlerCategory.UNKNOWN_BOT,
                should_prerender=True,
                confidence=0.85,
                details=f"Matched generic automated bot token: '{matched_term}'",
            )

        # 6. Human Browser verification
        has_browser_token = any(token in ua_lower for token in cls.BROWSER_TOKENS)
        if has_browser_token:
            return BotDetectionResponse(
                user_agent=user_agent,
                is_bot=False,
                bot_name=None,
                category=CrawlerCategory.BROWSER,
                should_prerender=False,
                confidence=0.95,
                details="Identified standard human browser client",
            )

        return BotDetectionResponse(
            user_agent=user_agent,
            is_bot=False,
            bot_name=None,
            category=CrawlerCategory.UNKNOWN_BOT,
            should_prerender=False,
            confidence=0.5,
            details="Unrecognized client User-Agent; default to human pass-through",
        )

    @classmethod
    def evaluate_route(cls, request: PrerenderDecisionRequest) -> PrerenderDecisionResponse:
        """Determine edge routing action, loop prevention, and caching policy."""
        if not isinstance(request.url, str) or not request.url.strip():
            raise ValueError("Target URL must be a non-empty string.")
        target_url = request.url.strip()
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in target_url):
            raise ValueError("Target URL must not contain control characters.")
        reasons: List[str] = []
        try:
            parsed = urlparse(target_url)
            _ = parsed.port
        except ValueError as exc:
            raise ValueError(f"Malformed target URL: {target_url[:120]}") from exc
        path = parsed.path.lower()

        # 1. Loop Prevention Check
        headers_lower = {k.lower(): v for k, v in request.headers.items()}
        if "x-prerender" in headers_lower or "x-in-prerender" in headers_lower:
            reasons.append("Infinite proxy loop prevented by X-Prerender / X-In-Prerender request header")
            return PrerenderDecisionResponse(
                action=PrerenderAction.PASS_THROUGH,
                target_url=target_url,
                forward_url=None,
                headers_to_add={},
                cache_ttl=0,
                reasons=reasons,
                is_loop_prevented=True,
            )

        # 2. Static Asset Bypass Check
        for ext in cls.STATIC_EXTENSIONS:
            if path.endswith(ext):
                reasons.append(f"Static asset extension detected ({ext}); bypassing dynamic prerendering")
                return PrerenderDecisionResponse(
                    action=PrerenderAction.PASS_THROUGH,
                    target_url=target_url,
                    forward_url=None,
                    headers_to_add={},
                    cache_ttl=request.cache_ttl_seconds,
                    reasons=reasons,
                    is_loop_prevented=False,
                )

        # 3. Crawler Identification
        bot_info = cls.detect_bot(request.user_agent)

        if bot_info.should_prerender:
            # Build forward URL
            base_service = request.prerender_service_url.rstrip("/")
            if not parsed.scheme:
                clean_target = f"https://{target_url.lstrip('/')}"
            else:
                clean_target = target_url

            forward_url = f"{base_service}/{clean_target}"
            headers_to_add = {
                "X-Prerender": "1",
                "X-Prerender-Engine": "Antigravity-Edge/1.0",
            }
            if request.prerender_token:
                headers_to_add["X-Prerender-Token"] = request.prerender_token

            reasons.append(
                f"Client detected as {bot_info.category.value} ({bot_info.bot_name or 'Bot'}); "
                "routing request to upstream dynamic prerender proxy"
            )
            return PrerenderDecisionResponse(
                action=PrerenderAction.PRERENDER,
                target_url=target_url,
                forward_url=forward_url,
                headers_to_add=headers_to_add,
                cache_ttl=request.cache_ttl_seconds,
                reasons=reasons,
                is_loop_prevented=False,
            )

        # Human Browser / non-prerender pass-through
        reasons.append(f"Client recognized as {bot_info.category.value}; serving origin application directly to browser")
        return PrerenderDecisionResponse(
            action=PrerenderAction.PASS_THROUGH,
            target_url=target_url,
            forward_url=None,
            headers_to_add={},
            cache_ttl=0,
            reasons=reasons,
            is_loop_prevented=False,
        )

    @classmethod
    def audit_parity(cls, request: ContentParityRequest) -> ContentParityResponse:
        """Perform strict differential DOM audit between prerendered snapshot and client HTML for Google cloaking penalties."""
        url = request.url.strip()
        violations: List[CloakingViolation] = []

        soup_prerender = BeautifulSoup(request.prerendered_html, "html.parser")
        soup_client = BeautifulSoup(request.client_html, "html.parser")

        # 1. Page Title Parity
        title_p = soup_prerender.find("title")
        title_c = soup_client.find("title")
        str_p = title_p.get_text().strip() if title_p else ""
        str_c = title_c.get_text().strip() if title_c else ""

        if not str_p and not str_c:
            title_similarity = 1.0
        elif not str_p or not str_c:
            title_similarity = 0.0
            violations.append(
                CloakingViolation(
                    severity="critical",
                    category="title_missing",
                    message="Title tag present in one version but completely missing in the other",
                    recommendation="Ensure the <title> tag is populated synchronously across both prerendered and client DOMs.",
                )
            )
        else:
            title_similarity = difflib.SequenceMatcher(None, str_p, str_c).ratio()
            if title_similarity < 0.80:
                violations.append(
                    CloakingViolation(
                        severity="warning",
                        category="title_divergence",
                        message=f"Page title differs between bot and human versions ({title_similarity:.0%} match: '{str_p}' vs '{str_c}')",
                        recommendation="Keep page title tags identical between prerendered snapshots and client DOM to avoid cloaking penalties.",
                    )
                )

        # 2. Meta Description Parity
        desc_p_tag = soup_prerender.find("meta", attrs={"name": "description"})
        desc_c_tag = soup_client.find("meta", attrs={"name": "description"})
        desc_p = desc_p_tag.get("content", "").strip() if desc_p_tag else ""
        desc_c = desc_c_tag.get("content", "").strip() if desc_c_tag else ""

        if not desc_p and not desc_c:
            description_similarity = 1.0
        elif not desc_p or not desc_c:
            description_similarity = 0.0
            violations.append(
                CloakingViolation(
                    severity="warning",
                    category="meta_description_missing",
                    message="Meta description tag is missing in either prerendered snapshot or client DOM",
                    recommendation="Ensure meta description tags are consistently provided across all renderings.",
                )
            )
        else:
            description_similarity = difflib.SequenceMatcher(None, desc_p, desc_c).ratio()
            if description_similarity < 0.75:
                violations.append(
                    CloakingViolation(
                        severity="warning",
                        category="meta_description_divergence",
                        message=f"Meta description divergence detected ({description_similarity:.0%} match)",
                        recommendation="Synchronize meta description text between prerendered and human views.",
                    )
                )

        # 3. Rel Canonical URL Parity
        canon_p_tag = soup_prerender.find("link", attrs={"rel": "canonical"})
        canon_c_tag = soup_client.find("link", attrs={"rel": "canonical"})
        canon_p = canon_p_tag.get("href", "").strip().lower() if canon_p_tag else ""
        canon_c = canon_c_tag.get("href", "").strip().lower() if canon_c_tag else ""

        if not canon_p and not canon_c:
            canonical_match = True
        elif canon_p == canon_c:
            canonical_match = True
        else:
            canonical_match = False
            violations.append(
                CloakingViolation(
                    severity="critical",
                    category="canonical_mismatch",
                    message=f"Rel-canonical mismatch: Prerendered '{canon_p}' vs Client '{canon_c}'",
                    recommendation="CRITICAL: Canonical URLs MUST match 100%. Canonical divergence is a direct signal of deceptive cloaking to Googlebot.",
                )
            )

        # 4. H1 & H2 Headings Similarity
        headings_p = [h.get_text().strip() for h in soup_prerender.find_all(["h1", "h2"]) if h.get_text().strip()]
        headings_c = [h.get_text().strip() for h in soup_client.find_all(["h1", "h2"]) if h.get_text().strip()]

        text_hp = " ".join(headings_p)
        text_hc = " ".join(headings_c)
        if not text_hp and not text_hc:
            heading_similarity = 1.0
        elif not text_hp or not text_hc:
            heading_similarity = 0.0
            violations.append(
                CloakingViolation(
                    severity="warning",
                    category="headings_missing",
                    message="Headings (H1/H2) found in one version but completely missing in the other",
                    recommendation="Ensure core heading structures are maintained identically across render versions.",
                )
            )
        else:
            heading_similarity = difflib.SequenceMatcher(None, text_hp, text_hc).ratio()
            if heading_similarity < 0.70:
                violations.append(
                    CloakingViolation(
                        severity="warning",
                        category="headings_divergence",
                        message=f"Headings diverge significantly ({heading_similarity:.0%} similarity)",
                        recommendation="Keep primary topical headings consistent between prerendered and client DOM.",
                    )
                )

        # 5. Visible Body Text Similarity (Jaccard & SequenceMatcher)
        def clean_body_text(soup: BeautifulSoup) -> str:
            clone = BeautifulSoup(str(soup), "html.parser")
            for tag in clone(["script", "style", "noscript", "svg", "header", "footer", "nav"]):
                tag.decompose()
            return " ".join(clone.get_text().split())

        body_p = clean_body_text(soup_prerender)
        body_c = clean_body_text(soup_client)

        tokens_p = set(re.findall(r"\w+", body_p.lower()))
        tokens_c = set(re.findall(r"\w+", body_c.lower()))

        if not tokens_p and not tokens_c:
            body_text_similarity = 1.0
        elif not tokens_p or not tokens_c:
            body_text_similarity = 0.0
            violations.append(
                CloakingViolation(
                    severity="critical",
                    category="body_text_empty",
                    message="Body text is present in one rendering but empty in the other",
                    recommendation="CRITICAL: Client view appears blank or stripped compared to prerender snapshot.",
                )
            )
        else:
            jaccard = len(tokens_p & tokens_c) / len(tokens_p | tokens_c)
            seq_sim = difflib.SequenceMatcher(None, body_p[:1500], body_c[:1500]).ratio()
            body_text_similarity = round(0.5 * jaccard + 0.5 * seq_sim, 4)

            if body_text_similarity < 0.60:
                violations.append(
                    CloakingViolation(
                        severity="critical",
                        category="body_text_discrepancy",
                        message=f"Substantial body text divergence ({body_text_similarity:.0%} similarity). Google may interpret this as content cloaking.",
                        recommendation="Align visible content between prerendered HTML and client-rendered DOM.",
                    )
                )

        # 6. Hyperlink Count Discrepancy
        links_p = len(soup_prerender.find_all("a", href=True))
        links_c = len(soup_client.find_all("a", href=True))
        link_count_ratio = round(links_p / max(1, links_c), 2)

        if link_count_ratio < 0.40 or link_count_ratio > 2.50:
            violations.append(
                CloakingViolation(
                    severity="warning",
                    category="link_count_divergence",
                    message=f"Link count discrepancy: Prerendered ({links_p} links) vs Client ({links_c} links; ratio {link_count_ratio})",
                    recommendation="Ensure navigation menus and internal hyperlinks are accessible in both versions so Googlebot discovers all crawl paths.",
                )
            )

        # 7. Calculate Cloaking Risk Score (0.0 to 100.0)
        risk = 0.0
        if not canonical_match:
            risk += 45.0
        if title_similarity < 0.80:
            risk += (1.0 - title_similarity) * 25.0
        if description_similarity < 0.75:
            risk += (1.0 - description_similarity) * 15.0
        if heading_similarity < 0.70:
            risk += (1.0 - heading_similarity) * 20.0
        if body_text_similarity < 0.60:
            risk += (1.0 - body_text_similarity) * 35.0
        if body_text_similarity < 0.25:
            risk += 15.0
        if link_count_ratio < 0.40 or link_count_ratio > 2.50:
            risk += 15.0

        cloaking_risk_score = round(min(100.0, max(0.0, risk)), 1)

        # Assign Risk Band
        if cloaking_risk_score <= 15.0:
            risk_band = CloakingRiskBand.SAFE
        elif cloaking_risk_score <= 35.0:
            risk_band = CloakingRiskBand.LOW
        elif cloaking_risk_score <= 65.0:
            risk_band = CloakingRiskBand.MODERATE
        elif cloaking_risk_score <= 85.0:
            risk_band = CloakingRiskBand.HIGH
        else:
            risk_band = CloakingRiskBand.CRITICAL

        is_compliant = (cloaking_risk_score <= 35.0) and canonical_match

        summary = (
            f"Anti-cloaking audit completed with risk score {cloaking_risk_score}/100 ({risk_band.value.upper()}). "
            f"Compliant: {is_compliant}. Total violations flagged: {len(violations)}."
        )

        return ContentParityResponse(
            url=url,
            cloaking_risk_score=cloaking_risk_score,
            risk_band=risk_band,
            is_compliant=is_compliant,
            title_similarity=round(title_similarity, 4),
            description_similarity=round(description_similarity, 4),
            canonical_match=canonical_match,
            heading_similarity=round(heading_similarity, 4),
            body_text_similarity=round(body_text_similarity, 4),
            link_count_ratio=link_count_ratio,
            violations=violations,
            summary=summary,
        )

    @classmethod
    def generate_rules(cls, request: EdgeRuleGenerateRequest) -> EdgeRuleGenerateResponse:
        """Synthesize production-ready Edge and CDN reverse proxy configuration rules."""
        platform = request.platform
        service_url = request.prerender_service_url.rstrip("/")
        token_hdr = f'request.headers.set("X-Prerender-Token", "{request.prerender_token}");' if request.prerender_token else ""
        cache_ttl = request.cache_ttl_seconds

        bot_pattern = (
            request.custom_bot_regex
            or "googlebot|bingbot|yandex|baiduspider|twitterbot|facebookexternalhit|linkedinbot|slackbot|whatsapp|telegrambot|gptbot|claudebot|perplexitybot"
        )

        if platform == EdgePlatform.CLOUDFLARE_WORKERS:
            filename = "worker.ts"
            code = f"""// Cloudflare Worker: Dynamic Prerender & Anti-Cloaking Crawler Routing
export default {{
  async fetch(request: Request, env: any, ctx: ExecutionContext): Promise<Response> {{
    const url = new URL(request.url);
    const userAgent = request.headers.get("user-agent") || "";
    const isPrerenderLoop = request.headers.has("x-prerender");

    // 1. Static asset extension exclusion
    const staticExts = /\\.(js|css|xml|less|png|jpg|jpeg|gif|pdf|doc|txt|ico|svg|woff2|woff|ttf)$/i;
    if (staticExts.test(url.pathname)) {{
      return fetch(request);
    }}

    // 2. Loop prevention
    if (isPrerenderLoop) {{
      return fetch(request);
    }}

    // 3. Crawler detection
    const botRegex = /({bot_pattern})/i;
    if (botRegex.test(userAgent)) {{
      const prerenderUrl = `{service_url}/${{encodeURIComponent(request.url)}}`;
      const newHeaders = new Headers(request.headers);
      newHeaders.set("X-Prerender", "1");
      {token_hdr}

      const cache = caches.default;
      let response = await cache.match(request);
      if (!response) {{
        response = await fetch(prerenderUrl, {{ headers: newHeaders }});
        const headers = new Headers(response.headers);
        headers.set("Cache-Control", "public, max-age={cache_ttl}, s-maxage={cache_ttl}");
        response = new Response(response.body, {{ ...response, headers }});
        ctx.waitUntil(cache.put(request, response.clone()));
      }}
      return response;
    }}

    return fetch(request);
  }}
}};
"""
            instructions = "Deploy this script to Cloudflare Workers or Pages Functions. Route incoming traffic for your apex/subdomain through the Worker."

        elif platform == EdgePlatform.FASTLY_VCL:
            filename = "default.vcl"
            fastly_token_line = (
                f'set req.http.X-Prerender-Token = "{request.prerender_token}";'
                if request.prerender_token
                else ""
            )
            code = f"""# Fastly VCL: Dynamic Prerendering Route Interception
sub vcl_recv {{
  #FASTLY recv

  # 1. Ignore static assets
  if (req.url.ext ~ "(?i)^(js|css|xml|less|png|jpg|jpeg|gif|pdf|doc|txt|ico|svg|woff|woff2)$") {{
    return(lookup);
  }}

  # 2. Prevent infinite proxy loops
  if (req.http.X-Prerender) {{
    return(lookup);
  }}

  # 3. Crawler user-agent matching
  if (req.http.User-Agent ~ "(?i)({bot_pattern})") {{
    set req.http.X-Prerender = "1";
    {fastly_token_line}
    set req.url = "/{service_url}/" + req.url;
    set req.backend = F_prerender_service;
  }}
}}

sub vcl_fetch {{
  #FASTLY fetch
  if (req.http.X-Prerender) {{
    set beresp.ttl = {cache_ttl}s;
    set beresp.http.Cache-Control = "public, max-age={cache_ttl}, s-maxage={cache_ttl}";
  }}
}}
"""
            instructions = "Insert these blocks into your Fastly VCL service configuration. Ensure a backend named 'F_prerender_service' points to your prerender host."

        elif platform == EdgePlatform.NGINX:
            filename = "nginx.conf"
            auth_header = f'proxy_set_header X-Prerender-Token "{request.prerender_token}";' if request.prerender_token else ""
            code = f"""# Nginx: Edge Prerendering Configuration
map $http_user_agent $prerender {{
    default 0;
    "~*({bot_pattern})" 1;
}}

server {{
    listen 80;
    server_name example.com;

    location / {{
        # 1. Bypass static files
        if ($uri ~* "\\.(js|css|xml|less|png|jpg|jpeg|gif|pdf|doc|txt|ico|svg|woff2)$") {{
            set $prerender 0;
        }}

        # 2. Loop prevention
        if ($http_x_prerender) {{
            set $prerender 0;
        }}

        # 3. Proxy to prerender cluster if bot
        if ($prerender = 1) {{
            rewrite .* /https://$host$request_uri break;
            proxy_pass {service_url};
            proxy_set_header X-Prerender 1;
            {auth_header}
            proxy_cache_valid 200 {cache_ttl // 60}m;
            break;
        }}

        # Regular client-side app / origin
        try_files $uri $uri/ /index.html;
    }}
}}
"""
            instructions = "Add the map block to your http context and the location configuration inside your server block. Reload Nginx with `nginx -s reload`."

        elif platform == EdgePlatform.APACHE:
            filename = ".htaccess"
            auth_env = f'RequestHeader set X-Prerender-Token "{request.prerender_token}" env=PRERENDER' if request.prerender_token else ""
            code = f"""# Apache .htaccess: Dynamic Prerender Crawler Routing
<IfModule mod_rewrite.c>
    RewriteEngine On

    # 1. Bypass static extensions
    RewriteCond %{{REQUEST_URI}} \\.(js|css|xml|less|png|jpg|jpeg|gif|pdf|doc|txt|ico|svg|woff2?)$ [NC]
    RewriteRule .* - [S=3]

    # 2. Prevent infinite proxy loops
    RewriteCond %{{HTTP:X-Prerender}} !^$
    RewriteRule .* - [S=2]

    # 3. Match search/social crawler User-Agents
    RewriteCond %{{HTTP_USER_AGENT}} ({bot_pattern}) [NC]
    RewriteRule ^(.*)$ {service_url}/https://%{{HTTP_HOST}}%{{REQUEST_URI}} [P,L,E=PRERENDER:1]

    <IfModule mod_headers.c>
        RequestHeader set X-Prerender "1" env=PRERENDER
        {auth_env}
    </IfModule>
</IfModule>
"""
            instructions = "Place this block into your public root .htaccess file. Ensure `mod_rewrite`, `mod_proxy`, and `mod_headers` are enabled."

        elif platform == EdgePlatform.NEXTJS_MIDDLEWARE:
            filename = "middleware.ts"
            token_code = f'requestHeaders.set("X-Prerender-Token", "{request.prerender_token}");' if request.prerender_token else ""
            code = f"""// Next.js App Router Edge Middleware (middleware.ts)
import {{ NextResponse }} from "next/server";
import type {{ NextRequest }} from "next/server";

export function middleware(request: NextRequest) {{
  const userAgent = request.headers.get("user-agent") || "";
  const isPrerender = request.headers.has("x-prerender");
  const url = request.nextUrl;

  // 1. Exclude static assets & internal Next.js assets
  if (
    url.pathname.startsWith("/_next") ||
    url.pathname.startsWith("/api") ||
    /\\.(js|css|xml|png|jpg|jpeg|gif|ico|svg|woff2?)$/i.test(url.pathname)
  ) {{
    return NextResponse.next();
  }}

  // 2. Loop prevention
  if (isPrerender) {{
    return NextResponse.next();
  }}

  // 3. Bot matching & rewrite
  const botRegex = /({bot_pattern})/i;
  if (botRegex.test(userAgent)) {{
    const prerenderUrl = new URL(
      `{service_url}/${{encodeURIComponent(request.url)}}`
    );
    const requestHeaders = new Headers(request.headers);
    requestHeaders.set("X-Prerender", "1");
    {token_code}

    const response = NextResponse.rewrite(prerenderUrl, {{
      request: {{
        headers: requestHeaders,
      }},
    }});
    response.headers.set("Cache-Control", "public, s-maxage={cache_ttl}, stale-while-revalidate=86400");
    return response;
  }}

  return NextResponse.next();
}}

export const config = {{
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico).*)"],
}};
"""
            instructions = "Place `middleware.ts` in your Next.js project root or `src/` directory. Next.js will execute this at the edge before serving routes."

        else:
            filename = "config.txt"
            code = f"# Generic Edge Routing: route crawlers matching '{bot_pattern}' to {service_url}"
            instructions = "Integrate into your reverse proxy or CDN edge compute layer."

        return EdgeRuleGenerateResponse(
            platform=platform,
            filename=filename,
            code=code.strip(),
            instructions=instructions,
        )

    @classmethod
    def get_catalog(cls) -> EdgePrerenderCatalogResponse:
        """Return authoritative standards catalog of crawler signatures and anti-cloaking policies."""
        return EdgePrerenderCatalogResponse(
            recognized_crawlers={
                "search_engines": list(cls.SEARCH_ENGINE_BOTS.values()),
                "ai_crawlers": list(cls.AI_CRAWLERS.values()),
                "social_preview_bots": list(cls.SOCIAL_PREVIEW_BOTS.values()),
                "seo_audit_tools": list(cls.SEO_AUDIT_BOTS.values()),
            },
            ignored_extensions=sorted(list(cls.STATIC_EXTENSIONS)),
            supported_platforms=[p.value for p in EdgePlatform],
            cloaking_policy_guidelines=[
                "Google Search Central: Dynamic rendering is acceptable only when serving essentially the same content.",
                "Serving substantially different content to search engines than to human users is considered Cloaking (a violation of Google Webmaster Guidelines).",
                "Rel-canonical URLs, Title tags, and primary H1 headings must remain identical across prerendered snapshots and client DOM.",
                "Ensure links and navigational hierarchies in prerendered HTML are crawlable and point to canonical destinations.",
                "Always implement the 'X-Prerender' loop prevention header to avoid recursive proxy storms.",
            ],
            best_practices=[
                "Configure edge CDN caching (s-maxage=86400) for prerendered snapshots to avoid high latency on search engine hits.",
                "Invalidate edge cache instantly via webhook on CMS publish / deployment events.",
                "Ensure client-side JavaScript finishes DOM hydration without wiping out prerendered elements.",
                "Audit DOM parity on staging pipelines prior to production release.",
            ],
        )

    # Aliases for route compatibility
    detect_crawler = detect_bot
    evaluate_routing = evaluate_route
    generate_edge_rules = generate_rules


