"""XML Sitemap, Index Partitioning & Robots.txt Crawler Directive Engine.

Supports both TASK-085 (Sitemaps 0.9 Partitioning & Robots.txt RFC 9309 Engine)
and TASK-107 (Multi-Type Extension Deep Audit & Canonical Parity Engine).
"""

from __future__ import annotations

import datetime
import html
import io
import re
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    RobotsPathTestRequest,
    RobotsPathTestResponse,
    RobotsRuleDirective,
    RobotsTxtGenerateRequest,
    RobotsTxtGenerateResponse,
    SitemapAuditGenerateRequest,
    SitemapAuditGenerateResponse,
    SitemapAuditUrlEntry,
    SitemapChangeFreq,
    SitemapExtensionType,
    SitemapGenerateRequest,
    SitemapGenerateResponse,
    SitemapHreflangEntry,
    SitemapImageEntry,
    SitemapIndexEntry,
    SitemapNewsEntry,
    SitemapParityAuditRequest,
    SitemapParityAuditResponse,
    SitemapParityItem,
    SitemapParseRequest,
    SitemapParseResponse,
    SitemapPartitionOutput,
    SitemapStandardsResponse,
    SitemapType,
    SitemapUrlEntry,
    SitemapVideoEntry,
)


class SitemapEngine:
    """Enterprise engine for auditing, validating, partitioning, and generating XML Sitemaps & robots.txt."""

    # Protocol & Extension Limits
    MAX_URLS_PER_SITEMAP: int = 50_000
    MAX_UNCOMPRESSED_BYTES: int = 52_428_800  # 50 MB
    MAX_NEWS_URLS: int = 1_000
    MAX_IMAGES_PER_URL: int = 1_000
    GZIP_THRESHOLD_BYTES: int = 10_485_760  # 10 MB
    GZIP_THRESHOLD_URLS: int = 10_000

    # Namespace URIs
    NS_SITEMAP: str = "http://www.sitemaps.org/schemas/sitemap/0.9"
    NS_IMAGE: str = "http://www.google.com/schemas/sitemap-image/1.1"
    NS_VIDEO: str = "http://www.google.com/schemas/sitemap-video/1.1"
    NS_NEWS: str = "http://www.google.com/schemas/sitemap-news/0.9"
    NS_XHTML: str = "http://www.w3.org/1999/xhtml"

    # Valid change frequencies
    VALID_CHANGEFREQS: Set[str] = {
        "always",
        "hourly",
        "daily",
        "weekly",
        "monthly",
        "yearly",
        "never",
    }

    # ==========================================================================
    # TASK-085: Sitemaps XML Generation, Partitioning & Robots.txt Engine
    # ==========================================================================

    @classmethod
    def generate_sitemap_xml(cls, entries: List[Any]) -> str:
        """Serialize a list of SitemapUrlEntry models into valid Sitemaps 0.9 XML."""
        has_images = any(hasattr(e, "images") and e.images for e in entries)
        has_news = any(hasattr(e, "news") and e.news for e in entries)

        buf = io.StringIO()
        buf.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        buf.write('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"')
        if has_images:
            buf.write('\n        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"')
        if has_news:
            buf.write('\n        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"')
        buf.write(">\n")

        for entry in entries:
            buf.write("  <url>\n")
            buf.write(f"    <loc>{html.escape(entry.loc)}</loc>\n")
            if getattr(entry, "lastmod", None):
                buf.write(f"    <lastmod>{html.escape(str(entry.lastmod))}</lastmod>\n")
            if getattr(entry, "changefreq", None):
                cf_val = entry.changefreq.value if isinstance(entry.changefreq, SitemapChangeFreq) else str(entry.changefreq)
                buf.write(f"    <changefreq>{html.escape(cf_val)}</changefreq>\n")
            if getattr(entry, "priority", None) is not None:
                buf.write(f"    <priority>{entry.priority}</priority>\n")

            # Image extension
            if getattr(entry, "images", None):
                for img in entry.images:
                    buf.write("    <image:image>\n")
                    buf.write(f"      <image:loc>{html.escape(img.loc)}</image:loc>\n")
                    if getattr(img, "title", None):
                        buf.write(f"      <image:title>{html.escape(img.title)}</image:title>\n")
                    if getattr(img, "caption", None):
                        buf.write(f"      <image:caption>{html.escape(img.caption)}</image:caption>\n")
                    buf.write("    </image:image>\n")

            # News extension
            if getattr(entry, "news", None):
                news = entry.news
                buf.write("    <news:news>\n")
                buf.write("      <news:publication>\n")
                buf.write(f"        <news:name>{html.escape(news.publication.name)}</news:name>\n")
                buf.write(f"        <news:language>{html.escape(news.publication.language)}</news:language>\n")
                buf.write("      </news:publication>\n")
                buf.write(f"      <news:publication_date>{html.escape(news.publication_date)}</news:publication_date>\n")
                buf.write(f"      <news:title>{html.escape(news.title)}</news:title>\n")
                buf.write("    </news:news>\n")

            buf.write("  </url>\n")

        buf.write("</urlset>\n")
        return buf.getvalue()

    @classmethod
    def generate_sitemap_index_xml(cls, sitemaps: List[Dict[str, Any]]) -> str:
        """Serialize a list of sub-sitemap locations into valid <sitemapindex> XML."""
        buf = io.StringIO()
        buf.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        buf.write('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')

        for sm in sitemaps:
            buf.write("  <sitemap>\n")
            buf.write(f"    <loc>{html.escape(sm['loc'])}</loc>\n")
            if "lastmod" in sm and sm["lastmod"]:
                buf.write(f"    <lastmod>{html.escape(str(sm['lastmod']))}</lastmod>\n")
            buf.write("  </sitemap>\n")

        buf.write("</sitemapindex>\n")
        return buf.getvalue()

    @classmethod
    def generate_partitioned_sitemaps(cls, request: SitemapGenerateRequest) -> SitemapGenerateResponse:
        """Split URL entries into partitions if exceeding limit, generating index XML as needed."""
        entries = request.entries
        total_urls = len(entries)
        limit = request.partition_limit
        base_url = (request.base_sitemap_url or "https://example.com").rstrip("/")

        if total_urls <= limit:
            content = cls.generate_sitemap_xml(entries)
            return SitemapGenerateResponse(
                is_partitioned=False,
                total_urls=total_urls,
                partition_count=1,
                index_xml=None,
                partitions=[
                    SitemapPartitionOutput(
                        filename="sitemap.xml",
                        url_count=total_urls,
                        xml_content=content,
                    )
                ],
            )

        # Exceeds limit -> partition into chunks
        partitions: List[SitemapPartitionOutput] = []
        index_entries: List[Dict[str, Any]] = []
        chunk_count = (total_urls + limit - 1) // limit

        for i in range(chunk_count):
            chunk = entries[i * limit : (i + 1) * limit]
            filename = f"sitemap-{i + 1}.xml"
            xml_str = cls.generate_sitemap_xml(chunk)
            partitions.append(
                SitemapPartitionOutput(
                    filename=filename,
                    url_count=len(chunk),
                    xml_content=xml_str,
                )
            )
            # Find latest lastmod in chunk if available
            latest_mod = None
            for item in chunk:
                if item.lastmod:
                    if not latest_mod or str(item.lastmod) > str(latest_mod):
                        latest_mod = str(item.lastmod)

            entry_dict: Dict[str, Any] = {"loc": f"{base_url}/{filename}"}
            if latest_mod:
                entry_dict["lastmod"] = latest_mod
            index_entries.append(entry_dict)

        index_xml = cls.generate_sitemap_index_xml(index_entries)
        return SitemapGenerateResponse(
            is_partitioned=True,
            total_urls=total_urls,
            partition_count=len(partitions),
            index_xml=index_xml,
            partitions=partitions,
        )

    @classmethod
    def partition_sitemap(cls, request: SitemapGenerateRequest) -> SitemapGenerateResponse:
        """Alias for generate_partitioned_sitemaps."""
        return cls.generate_partitioned_sitemaps(request)

    @classmethod
    def format_robots_txt(cls, request: RobotsTxtGenerateRequest) -> str:
        """Format a structured robots.txt string according to RFC 9309 specifications."""
        lines: List[str] = []
        for rule in request.rules:
            lines.append(f"User-agent: {rule.user_agent}")
            for allow_path in rule.allow:
                lines.append(f"Allow: {allow_path}")
            for disallow_path in rule.disallow:
                lines.append(f"Disallow: {disallow_path}")
            if rule.crawl_delay is not None:
                lines.append(f"Crawl-delay: {rule.crawl_delay}")
            lines.append("")

        for sm in request.sitemaps:
            lines.append(f"Sitemap: {sm}")

        if request.host:
            lines.append(f"Host: {request.host}")

        return "\n".join(lines).strip() + "\n"

    @classmethod
    def generate_robots_txt(cls, request: RobotsTxtGenerateRequest) -> str:
        """Alias for format_robots_txt."""
        return cls.format_robots_txt(request)

    @classmethod
    def test_robots_path(cls, request: RobotsPathTestRequest) -> RobotsPathTestResponse:
        """Evaluate crawler access for a path using RFC 9309 longest-match precedence."""
        content = request.robots_txt
        target_ua = request.user_agent.strip().lower()
        target_path = request.path.strip()

        # Parse robots.txt into records keyed by user-agent
        # A record contains a list of (directive, path_pattern, original_line)
        records: Dict[str, List[Tuple[str, str, str]]] = {}
        current_uas: List[str] = []
        in_directive_block = False

        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue

            # Strip inline comments
            if "#" in line:
                line = line.split("#", 1)[0].strip()

            if ":" not in line:
                continue

            key, val = line.split(":", 1)
            key = key.strip().lower()
            val = val.strip()

            if key == "user-agent":
                ua = val.lower()
                if in_directive_block:
                    current_uas = []
                    in_directive_block = False
                current_uas.append(ua)
                if ua not in records:
                    records[ua] = []
            elif key in ("allow", "disallow"):
                in_directive_block = True
                for ua in current_uas:
                    records[ua].append((key, val, f"{key.capitalize()}: {val}"))
            else:
                pass

        # Match target_ua to record: exact or prefix/substring, else fallback to *
        matched_ua = None
        if target_ua in records:
            matched_ua = target_ua
        else:
            for ua in records:
                if ua != "*" and (ua in target_ua or target_ua in ua):
                    matched_ua = ua
                    break

        if not matched_ua:
            if "*" in records:
                matched_ua = "*"

        if not matched_ua:
            return RobotsPathTestResponse(
                path=target_path,
                user_agent=request.user_agent,
                is_allowed=True,
                matched_rule=None,
                reason=f"Path '{target_path}' is allowed by default (no rules found for user-agent).",
            )

        rules = records[matched_ua]
        if not rules:
            return RobotsPathTestResponse(
                path=target_path,
                user_agent=request.user_agent,
                is_allowed=True,
                matched_rule=None,
                reason=f"Path '{target_path}' is allowed by default (empty rules for user-agent).",
            )

        # RFC 9309 Pattern matching
        best_rule: Optional[Tuple[str, str, str]] = None
        best_length: int = -1

        for directive, pattern, original_line in rules:
            if not pattern:
                # An empty Disallow: pattern has no effect / allows everything
                continue

            # Pattern match using regex
            # Escaping: escape regex symbols except * and trailing $
            regex_pat = "^"
            i = 0
            n = len(pattern)
            while i < n:
                c = pattern[i]
                if c == "*":
                    regex_pat += ".*"
                elif c == "$" and i == n - 1:
                    regex_pat += "$"
                else:
                    regex_pat += re.escape(c)
                i += 1

            # In RFC 9309, if pattern doesn't end with $, it's a prefix match
            if not pattern.endswith("$"):
                regex_pat += ".*"

            if re.match(regex_pat, target_path):
                # Specificity is measured by length of the pattern
                pat_len = len(pattern)
                if pat_len > best_length:
                    best_length = pat_len
                    best_rule = (directive, pattern, original_line)
                elif pat_len == best_length and best_rule is not None:
                    # Allow beats Disallow on tiebreaker
                    if directive == "allow" and best_rule[0] == "disallow":
                        best_rule = (directive, pattern, original_line)

        if best_rule is None:
            return RobotsPathTestResponse(
                path=target_path,
                user_agent=request.user_agent,
                is_allowed=True,
                matched_rule=None,
                reason=f"Path '{target_path}' is allowed by default (no matching rule).",
            )

        directive, pattern, original_line = best_rule
        is_allowed = directive == "allow"
        reason = (
            f"Path '{target_path}' allowed by rule '{original_line}'."
            if is_allowed
            else f"Path '{target_path}' disallowed by rule '{original_line}'."
        )

        return RobotsPathTestResponse(
            path=target_path,
            user_agent=request.user_agent,
            is_allowed=is_allowed,
            matched_rule=original_line,
            reason=reason,
        )

    # ==========================================================================
    # TASK-107: Multi-Type Extension Deep Audit & Canonical Parity Engine
    # ==========================================================================

    @classmethod
    def validate_w3c_datetime(
        cls, dt_str: str, now: Optional[datetime.datetime] = None
    ) -> Tuple[bool, Optional[str]]:
        """Validate date string against W3C Datetime formats (ISO 8601 subset)."""
        if not dt_str:
            return False, "Timestamp string is empty."

        clean = dt_str.strip()
        parsed_dt: Optional[datetime.datetime] = None

        # Format 1: YYYY-MM-DD
        if re.fullmatch(r"^\d{4}-\d{2}-\d{2}$", clean):
            try:
                parsed_dt = datetime.datetime.strptime(clean, "%Y-%m-%d").replace(
                    tzinfo=datetime.timezone.utc
                )
            except ValueError:
                return False, f"Invalid calendar date: '{clean}'"

        # Format 2: YYYY-MM-DDThh:mm:ssTZD (e.g. +00:00 or Z)
        elif "T" in clean or "t" in clean:
            try:
                iso_str = clean.replace("Z", "+00:00")
                parsed_dt = datetime.datetime.fromisoformat(iso_str)
                if parsed_dt.tzinfo is None:
                    parsed_dt = parsed_dt.replace(tzinfo=datetime.timezone.utc)
            except Exception:
                return False, f"Invalid ISO 8601 / W3C Datetime format: '{clean}'"
        else:
            return (
                False,
                f"Date '{clean}' does not match W3C Datetime (YYYY-MM-DD or YYYY-MM-DDThh:mm:ss+TZ).",
            )

        current_now = now or datetime.datetime.now(datetime.timezone.utc)
        if parsed_dt and parsed_dt > current_now + datetime.timedelta(minutes=15):
            return False, f"Timestamp '{clean}' is set in the future."

        return True, None

    def parse_sitemap(self, request: SitemapParseRequest) -> SitemapParseResponse:
        """Parse XML string, validate Sitemaps 0.9 protocol, extract all extensions."""
        raw_xml = request.xml_content.strip()
        if not raw_xml:
            raise ValueError("Sitemap XML content cannot be empty.")

        uncompressed_size_bytes = len(raw_xml.encode("utf-8"))
        schema_violations: List[str] = []
        syntax_errors: List[str] = []

        if (request.file_size_bytes and request.file_size_bytes > self.MAX_UNCOMPRESSED_BYTES) or (
            uncompressed_size_bytes > self.MAX_UNCOMPRESSED_BYTES
        ):
            schema_violations.append(
                f"Sitemap file size exceeds 50MB protocol limit (size: {uncompressed_size_bytes / (1024 * 1024):.1f} MB)."
            )

        try:
            root = ET.fromstring(raw_xml)
        except ET.ParseError as e:
            syntax_errors.append(f"Fatal XML Parse Error at line {e.position[0]}: {e.msg}")
            return SitemapParseResponse(
                sitemap_type=SitemapType.URLSET,
                total_urls_or_sitemaps=0,
                extensions_detected=[],
                urls=[],
                sitemaps=[],
                is_valid_xml=False,
                syntax_errors=syntax_errors,
                schema_violations=schema_violations,
                uncompressed_size_bytes=uncompressed_size_bytes,
                health_score=0.0,
                health_status="CRITICAL",
                recommendations=["Fix XML syntax error before submitting sitemap to search engines."],
            )

        tag_name = root.tag.split("}")[-1] if "}" in root.tag else root.tag

        if tag_name == "sitemapindex":
            return self._parse_sitemap_index(
                root, uncompressed_size_bytes, schema_violations, syntax_errors
            )
        elif tag_name == "urlset":
            return self._parse_urlset(
                root, uncompressed_size_bytes, schema_violations, syntax_errors
            )
        else:
            schema_violations.append(
                f"Invalid sitemap root element '<{root.tag}>'. Root tag must be <urlset> or <sitemapindex>."
            )
            return SitemapParseResponse(
                sitemap_type=SitemapType.URLSET,
                total_urls_or_sitemaps=0,
                extensions_detected=[],
                urls=[],
                sitemaps=[],
                is_valid_xml=True,
                syntax_errors=[],
                schema_violations=schema_violations,
                uncompressed_size_bytes=uncompressed_size_bytes,
                health_score=10.0,
                health_status="CRITICAL",
                recommendations=["Ensure the XML root element is either <urlset> or <sitemapindex>."],
            )

    @staticmethod
    def _parse_http_url(raw_url: Any) -> Tuple[Optional[urllib.parse.ParseResult], Optional[str]]:
        """Parse and validate an absolute http(s) URL without crashing on malformed IPv6, bad ports, or control chars."""
        if not isinstance(raw_url, str):
            return None, "URL must be a string."
        cleaned = raw_url.strip()
        if not cleaned:
            return None, "URL cannot be empty."
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return None, "URL must not contain control characters."
        try:
            parsed = urllib.parse.urlparse(cleaned)
            _ = parsed.port
        except ValueError as exc:
            return None, f"malformed URL ({exc})"
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            return None, "must be absolute http(s) with a valid host"
        return parsed, None

    def _parse_sitemap_index(
        self,
        root: ET.Element,
        uncompressed_size_bytes: int,
        schema_violations: List[str],
        syntax_errors: List[str],
    ) -> SitemapParseResponse:
        """Parse <sitemapindex> and children <sitemap>."""
        sitemap_entries: List[SitemapIndexEntry] = []
        now = datetime.datetime.now(datetime.timezone.utc)

        for sitemap_node in root:
            node_tag = sitemap_node.tag.split("}")[-1] if "}" in sitemap_node.tag else sitemap_node.tag
            if node_tag != "sitemap":
                continue

            entry_issues: List[str] = []
            loc_val: Optional[str] = None
            lastmod_val: Optional[str] = None

            for child in sitemap_node:
                child_tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                val = (child.text or "").strip()
                if child_tag == "loc":
                    loc_val = val
                elif child_tag == "lastmod":
                    lastmod_val = val

            if not loc_val:
                entry_issues.append("Missing required <loc> tag in <sitemap> entry.")
            else:
                _parsed_loc, loc_err = self._parse_http_url(loc_val)
                if loc_err:
                    entry_issues.append(f"Sub-sitemap URL '{loc_val}' {loc_err}.")

            if lastmod_val:
                is_valid, err = self.validate_w3c_datetime(lastmod_val, now=now)
                if not is_valid:
                    entry_issues.append(f"Invalid <lastmod> '{lastmod_val}': {err}")

            sitemap_entries.append(
                SitemapIndexEntry(
                    loc=loc_val or "",
                    lastmod=lastmod_val,
                    issues=entry_issues,
                )
            )

        total = len(sitemap_entries)
        if total > self.MAX_URLS_PER_SITEMAP:
            schema_violations.append(
                f"Sitemap index contains {total:,} sub-sitemaps, exceeding the 50,000 maximum limit."
            )

        score = 100.0
        if schema_violations:
            score -= min(40.0, len(schema_violations) * 20.0)

        entries_with_issues = sum(1 for e in sitemap_entries if e.issues)
        if total > 0:
            score -= min(50.0, (entries_with_issues / total) * 50.0)

        score = max(0.0, round(score, 1))
        status = self._score_to_status(score)

        recommendations: List[str] = []
        if total > self.MAX_URLS_PER_SITEMAP:
            recommendations.append("Split sitemap index into multiple nested indices.")
        if entries_with_issues > 0:
            recommendations.append(f"Fix URL formatting or invalid lastmod dates across {entries_with_issues} sub-sitemaps.")

        return SitemapParseResponse(
            sitemap_type=SitemapType.SITEMAP_INDEX,
            total_urls_or_sitemaps=total,
            extensions_detected=[SitemapExtensionType.STANDARD],
            urls=[],
            sitemaps=sitemap_entries,
            is_valid_xml=True,
            syntax_errors=syntax_errors,
            schema_violations=schema_violations,
            uncompressed_size_bytes=uncompressed_size_bytes,
            health_score=score,
            health_status=status,
            recommendations=recommendations,
        )

    def _parse_urlset(
        self,
        root: ET.Element,
        uncompressed_size_bytes: int,
        schema_violations: List[str],
        syntax_errors: List[str],
    ) -> SitemapParseResponse:
        """Parse <urlset> with standard tags and extensions."""
        url_entries: List[SitemapAuditUrlEntry] = []
        extensions_detected: Set[SitemapExtensionType] = {SitemapExtensionType.STANDARD}
        now = datetime.datetime.now(datetime.timezone.utc)
        news_entries_count = 0

        for url_node in root:
            node_tag = url_node.tag.split("}")[-1] if "}" in url_node.tag else url_node.tag
            if node_tag != "url":
                continue

            entry_issues: List[str] = []
            loc_val: Optional[str] = None
            lastmod_val: Optional[str] = None
            changefreq_val: Optional[str] = None
            priority_val: Optional[float] = None
            images: List[SitemapImageEntry] = []
            videos: List[SitemapVideoEntry] = []
            news_entry: Optional[SitemapNewsEntry] = None
            hreflang_links: List[SitemapHreflangEntry] = []

            for child in url_node:
                ns = ""
                tag = child.tag
                if "}" in tag:
                    ns, tag = tag.split("}", 1)
                    ns = ns.lstrip("{")

                val = (child.text or "").strip()

                if tag == "loc" and (not ns or ns == self.NS_SITEMAP):
                    loc_val = val
                elif tag == "lastmod" and (not ns or ns == self.NS_SITEMAP):
                    lastmod_val = val
                elif tag == "changefreq" and (not ns or ns == self.NS_SITEMAP):
                    if val.lower() in self.VALID_CHANGEFREQS:
                        changefreq_val = val.lower()
                    else:
                        entry_issues.append(f"Invalid changefreq value: '{val}'.")
                elif tag == "priority" and (not ns or ns == self.NS_SITEMAP):
                    try:
                        p_float = float(val)
                        if 0.0 <= p_float <= 1.0:
                            priority_val = p_float
                        else:
                            entry_issues.append(f"Priority '{val}' must be between 0.0 and 1.0.")
                    except ValueError:
                        entry_issues.append(f"Non-numeric priority value: '{val}'.")

                elif tag == "image" or "image" in ns:
                    extensions_detected.add(SitemapExtensionType.IMAGE)
                    img_item = self._parse_image_node(child, entry_issues)
                    if img_item:
                        images.append(img_item)

                elif tag == "video" or "video" in ns:
                    extensions_detected.add(SitemapExtensionType.VIDEO)
                    vid_item = self._parse_video_node(child, entry_issues)
                    if vid_item:
                        videos.append(vid_item)

                elif tag == "news" or "news" in ns:
                    extensions_detected.add(SitemapExtensionType.NEWS)
                    news_entries_count += 1
                    news_item = self._parse_news_node(child, entry_issues, now)
                    if news_item:
                        news_entry = news_item

                elif tag == "link" or "xhtml" in ns:
                    rel = child.attrib.get("rel", "")
                    hreflang = child.attrib.get("hreflang", "")
                    href = child.attrib.get("href", "")
                    if rel.lower() == "alternate" and hreflang and href:
                        extensions_detected.add(SitemapExtensionType.HREFLANG)
                        hreflang_links.append(SitemapHreflangEntry(hreflang=hreflang, href=href))

            if not loc_val:
                entry_issues.append("Missing required <loc> tag.")
            else:
                _parsed_loc, loc_err = self._parse_http_url(loc_val)
                if loc_err:
                    entry_issues.append(f"URL '{loc_val}' {loc_err}.")

            if lastmod_val:
                is_valid, err = self.validate_w3c_datetime(lastmod_val, now=now)
                if not is_valid:
                    entry_issues.append(f"Invalid <lastmod> '{lastmod_val}': {err}")

            if len(images) > self.MAX_IMAGES_PER_URL:
                entry_issues.append(
                    f"URL contains {len(images)} images, exceeding Google's limit of 1,000 images per URL."
                )

            url_entries.append(
                SitemapAuditUrlEntry(
                    loc=loc_val or "",
                    lastmod=lastmod_val,
                    changefreq=changefreq_val,
                    priority=priority_val,
                    images=images,
                    videos=videos,
                    news=news_entry,
                    hreflang_alternates=hreflang_links,
                    issues=entry_issues,
                )
            )

        total = len(url_entries)
        if total > self.MAX_URLS_PER_SITEMAP:
            schema_violations.append(
                f"Sitemap contains {total:,} URLs, exceeding the 50,000 maximum limit per sitemap file."
            )

        if news_entries_count > self.MAX_NEWS_URLS:
            schema_violations.append(
                f"News sitemap contains {news_entries_count:,} articles, exceeding the 1,000 limit for Google News."
            )

        score = 100.0
        if schema_violations:
            score -= min(40.0, len(schema_violations) * 20.0)

        entries_with_issues = sum(1 for e in url_entries if e.issues)
        if total > 0:
            score -= min(50.0, (entries_with_issues / total) * 50.0)

        score = max(0.0, round(score, 1))
        status = self._score_to_status(score)

        recommendations: List[str] = []
        if total > self.MAX_URLS_PER_SITEMAP:
            recommendations.append("Split large sitemap into multiple sitemaps under a <sitemapindex>.")
        if news_entries_count > self.MAX_NEWS_URLS:
            recommendations.append("Limit Google News sitemap to 1,000 articles published in the last 48 hours.")
        if entries_with_issues > 0:
            recommendations.append(f"Resolve issues detected on {entries_with_issues} URL entries.")

        return SitemapParseResponse(
            sitemap_type=SitemapType.URLSET,
            total_urls_or_sitemaps=total,
            extensions_detected=sorted(list(extensions_detected)),
            urls=url_entries,
            sitemaps=[],
            is_valid_xml=True,
            syntax_errors=syntax_errors,
            schema_violations=schema_violations,
            uncompressed_size_bytes=uncompressed_size_bytes,
            health_score=score,
            health_status=status,
            recommendations=recommendations,
        )

    def _parse_image_node(
        self, node: ET.Element, entry_issues: List[str]
    ) -> Optional[SitemapImageEntry]:
        """Parse <image:image> child elements."""
        loc = None
        caption = None
        geo_location = None
        title = None
        license_url = None

        for child in node:
            tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            val = (child.text or "").strip()
            if tag == "loc":
                loc = val
            elif tag == "caption":
                caption = val
            elif tag == "geo_location":
                geo_location = val
            elif tag == "title":
                title = val
            elif tag == "license":
                license_url = val

        if not loc:
            entry_issues.append("Image extension <image:image> is missing required <image:loc>.")
            return None

        return SitemapImageEntry(
            loc=loc,
            caption=caption,
            geo_location=geo_location,
            title=title,
            license=license_url,
        )

    def _parse_video_node(
        self, node: ET.Element, entry_issues: List[str]
    ) -> Optional[SitemapVideoEntry]:
        """Parse <video:video> child elements."""
        thumb = None
        title = None
        desc = None
        content_loc = None
        player_loc = None
        duration = None
        pub_date = None
        exp_date = None
        family_friendly = True
        live = False

        for child in node:
            tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            val = (child.text or "").strip()
            if tag == "thumbnail_loc":
                thumb = val
            elif tag == "title":
                title = val
            elif tag == "description":
                desc = val
            elif tag == "content_loc":
                content_loc = val
            elif tag == "player_loc":
                player_loc = val
            elif tag == "duration":
                try:
                    dur_int = int(val)
                    if 1 <= dur_int <= 28800:
                        duration = dur_int
                    else:
                        entry_issues.append(f"Video duration '{val}' must be between 1 and 28,800 seconds.")
                except ValueError:
                    entry_issues.append(f"Non-integer video duration '{val}'.")
            elif tag == "publication_date":
                pub_date = val
            elif tag == "expiration_date":
                exp_date = val
            elif tag == "family_friendly":
                family_friendly = val.lower() != "no"
            elif tag == "live":
                live = val.lower() == "yes"

        if not thumb or not title or not desc:
            entry_issues.append("Video extension is missing required thumbnail_loc, title, or description.")
            return None

        if not content_loc and not player_loc:
            entry_issues.append("Video extension requires at least one of <video:content_loc> or <video:player_loc>.")
            return None

        return SitemapVideoEntry(
            thumbnail_loc=thumb,
            title=title,
            description=desc,
            content_loc=content_loc,
            player_loc=player_loc,
            duration_seconds=duration,
            publication_date=pub_date,
            expiration_date=exp_date,
            family_friendly=family_friendly,
            live=live,
        )

    def _parse_news_node(
        self, node: ET.Element, entry_issues: List[str], now: datetime.datetime
    ) -> Optional[SitemapNewsEntry]:
        """Parse <news:news> child elements."""
        pub_name = None
        pub_lang = None
        pub_date = None
        title = None

        for child in node:
            tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            if tag == "publication":
                for sub in child:
                    sub_tag = sub.tag.split("}")[-1] if "}" in sub.tag else sub.tag
                    val = (sub.text or "").strip()
                    if sub_tag == "name":
                        pub_name = val
                    elif sub_tag == "language":
                        pub_lang = val
            elif tag == "publication_date":
                pub_date = (child.text or "").strip()
            elif tag == "title":
                title = (child.text or "").strip()

        if not pub_name or not pub_lang or not pub_date or not title:
            entry_issues.append(
                "News extension missing required fields (publication name, language, publication_date, or title)."
            )
            return None

        is_valid, err = self.validate_w3c_datetime(pub_date, now=now)
        if not is_valid:
            entry_issues.append(f"Invalid news publication_date '{pub_date}': {err}")
        else:
            try:
                p_dt = datetime.datetime.fromisoformat(pub_date.replace("Z", "+00:00"))
                if p_dt.tzinfo is None:
                    p_dt = p_dt.replace(tzinfo=datetime.timezone.utc)
                if now - p_dt > datetime.timedelta(hours=48):
                    entry_issues.append(
                        f"News article publication date '{pub_date}' is older than 48 hours (Google News requirement)."
                    )
            except Exception:
                pass

        return SitemapNewsEntry(
            publication_name=pub_name,
            publication_language=pub_lang,
            publication_date=pub_date,
            title=title,
        )

    def audit_parity(self, request: SitemapParityAuditRequest) -> SitemapParityAuditResponse:
        """Reconcile sitemap URLs against actual crawled status codes and canonical tags."""
        sitemap_urls = [u.strip() for u in request.sitemap_urls if u.strip()]
        if not sitemap_urls:
            raise ValueError("sitemap_urls cannot be empty.")

        crawled_map: Dict[str, SitemapParityItem] = {
            item.url.strip(): item for item in request.crawled_pages if item.url.strip()
        }

        total_sitemap_urls = len(sitemap_urls)
        seen_urls: Set[str] = set()
        duplicate_urls: List[str] = []
        non_canonical_urls: List[str] = []
        non_200_urls: Dict[str, List[str]] = {}
        noindex_urls: List[str] = []
        robots_blocked_urls: List[str] = []
        valid_canonical_indexable_urls: int = 0

        for url in sitemap_urls:
            is_valid = True
            if url in seen_urls:
                duplicate_urls.append(url)
                is_valid = False
            seen_urls.add(url)

            crawled = crawled_map.get(url)

            if crawled:
                if crawled.status_code != 200:
                    is_valid = False
                    sc_key = str(crawled.status_code)
                    non_200_urls.setdefault(sc_key, []).append(url)

                if crawled.canonical_url:
                    clean_target = crawled.canonical_url.strip()
                    if clean_target.rstrip("/") != url.rstrip("/"):
                        is_valid = False
                        non_canonical_urls.append(url)

                if crawled.meta_robots and "noindex" in crawled.meta_robots.lower():
                    is_valid = False
                    noindex_urls.append(url)

                if not crawled.is_robots_allowed:
                    is_valid = False
                    robots_blocked_urls.append(url)

            if is_valid:
                valid_canonical_indexable_urls += 1

        sitemap_set = set(sitemap_urls)
        orphan_urls: List[str] = []
        for c_url, c_item in crawled_map.items():
            if c_item.status_code == 200 and c_item.is_robots_allowed:
                if not (c_item.meta_robots and "noindex" in c_item.meta_robots.lower()):
                    if c_url not in sitemap_set:
                        orphan_urls.append(c_url)

        penalty = 0.0
        penalty += min(40.0, sum(len(urls) for urls in non_200_urls.values()) * 8.0)
        penalty += min(30.0, len(non_canonical_urls) * 6.0)
        penalty += min(30.0, len(noindex_urls) * 6.0)
        penalty += min(20.0, len(robots_blocked_urls) * 5.0)
        penalty += min(10.0, len(duplicate_urls) * 2.0)

        health_score = max(0.0, round(100.0 - penalty, 1))
        health_status = self._score_to_status(health_score)

        recommendations: List[str] = []
        if non_200_urls:
            status_summary = ", ".join(f"{code} ({len(u)})" for code, u in non_200_urls.items())
            recommendations.append(
                f"Remove non-200 URLs from sitemap: {status_summary}. Search engines waste crawl budget on error and redirected pages."
            )
        if non_canonical_urls:
            recommendations.append(
                f"Prune {len(non_canonical_urls)} non-canonical URLs from sitemap. Sitemaps must contain only authoritative canonical URLs."
            )
        if noindex_urls:
            recommendations.append(
                f"Remove {len(noindex_urls)} noindex URLs. Submitting noindex URLs in sitemaps causes contradictory crawl signals."
            )
        if robots_blocked_urls:
            recommendations.append(
                f"Remove {len(robots_blocked_urls)} robots.txt disallowed URLs or adjust robots.txt rules."
            )
        if duplicate_urls:
            recommendations.append(f"Deduplicate {len(duplicate_urls)} repeated URL entries in sitemap.")
        if orphan_urls:
            recommendations.append(
                f"Add {len(orphan_urls)} discovered canonical pages to the sitemap to accelerate search engine indexing."
            )

        return SitemapParityAuditResponse(
            total_sitemap_urls=total_sitemap_urls,
            valid_canonical_indexable_urls=valid_canonical_indexable_urls,
            non_canonical_urls=non_canonical_urls,
            non_200_urls=non_200_urls,
            noindex_urls=noindex_urls,
            robots_blocked_urls=robots_blocked_urls,
            duplicate_urls=duplicate_urls,
            orphan_urls=orphan_urls,
            health_score=health_score,
            health_status=health_status,
            recommendations=recommendations,
        )

    def generate_sitemap(self, request: SitemapAuditGenerateRequest) -> SitemapAuditGenerateResponse:
        """Programmatically serialize standard XML sitemap or sitemap index with full extensions."""
        if request.is_index:
            if not request.sitemaps:
                raise ValueError("sitemaps list cannot be empty when is_index=True.")
            return self._generate_index(request)
        else:
            if not request.urls:
                raise ValueError("urls list cannot be empty when is_index=False.")
            return self._generate_urlset_audit(request)

    def _generate_urlset_audit(self, request: SitemapAuditGenerateRequest) -> SitemapAuditGenerateResponse:
        """Generate XML <urlset> for TASK-107 audit generate."""
        has_image = any(len(u.images) > 0 for u in request.urls)
        has_video = any(len(u.videos) > 0 for u in request.urls)
        has_news = any(u.news is not None for u in request.urls)
        has_xhtml = any(len(u.hreflang_alternates) > 0 for u in request.urls)

        buf = io.StringIO()
        buf.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        buf.write('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"')
        if has_image:
            buf.write('\n        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"')
        if has_video:
            buf.write('\n        xmlns:video="http://www.google.com/schemas/sitemap-video/1.1"')
        if has_news:
            buf.write('\n        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"')
        if has_xhtml:
            buf.write('\n        xmlns:xhtml="http://www.w3.org/1999/xhtml"')
        buf.write(">\n")

        for u in request.urls:
            _parsed_u, u_err = self._parse_http_url(u.loc)
            if u_err:
                raise ValueError(f"Invalid sitemap URL '{u.loc}': {u_err}")
            buf.write("  <url>\n")
            buf.write(f"    <loc>{html.escape(u.loc)}</loc>\n")
            if u.lastmod:
                buf.write(f"    <lastmod>{html.escape(u.lastmod)}</lastmod>\n")
            if u.changefreq:
                buf.write(f"    <changefreq>{html.escape(u.changefreq)}</changefreq>\n")
            if u.priority is not None:
                buf.write(f"    <priority>{u.priority:.1f}</priority>\n")

            for alt in u.hreflang_alternates:
                buf.write(
                    f'    <xhtml:link rel="alternate" hreflang="{html.escape(alt.hreflang)}" '
                    f'href="{html.escape(alt.href)}"/>\n'
                )

            for img in u.images:
                buf.write("    <image:image>\n")
                buf.write(f"      <image:loc>{html.escape(img.loc)}</image:loc>\n")
                if img.title:
                    buf.write(f"      <image:title>{html.escape(img.title)}</image:title>\n")
                if img.caption:
                    buf.write(f"      <image:caption>{html.escape(img.caption)}</image:caption>\n")
                if img.geo_location:
                    buf.write(f"      <image:geo_location>{html.escape(img.geo_location)}</image:geo_location>\n")
                if img.license:
                    buf.write(f"      <image:license>{html.escape(img.license)}</image:license>\n")
                buf.write("    </image:image>\n")

            for vid in u.videos:
                buf.write("    <video:video>\n")
                buf.write(f"      <video:thumbnail_loc>{html.escape(vid.thumbnail_loc)}</video:thumbnail_loc>\n")
                buf.write(f"      <video:title>{html.escape(vid.title)}</video:title>\n")
                buf.write(f"      <video:description>{html.escape(vid.description)}</video:description>\n")
                if vid.content_loc:
                    buf.write(f"      <video:content_loc>{html.escape(vid.content_loc)}</video:content_loc>\n")
                elif vid.player_loc:
                    buf.write(f"      <video:player_loc>{html.escape(vid.player_loc)}</video:player_loc>\n")
                if vid.duration_seconds:
                    buf.write(f"      <video:duration>{vid.duration_seconds}</video:duration>\n")
                if vid.publication_date:
                    buf.write(f"      <video:publication_date>{html.escape(vid.publication_date)}</video:publication_date>\n")
                if vid.expiration_date:
                    buf.write(f"      <video:expiration_date>{html.escape(vid.expiration_date)}</video:expiration_date>\n")
                if vid.family_friendly is not None:
                    buf.write(f"      <video:family_friendly>{'yes' if vid.family_friendly else 'no'}</video:family_friendly>\n")
                if vid.live:
                    buf.write("      <video:live>yes</video:live>\n")
                buf.write("    </video:video>\n")

            if u.news:
                buf.write("    <news:news>\n")
                buf.write("      <news:publication>\n")
                buf.write(f"        <news:name>{html.escape(u.news.publication_name)}</news:name>\n")
                buf.write(f"        <news:language>{html.escape(u.news.publication_language)}</news:language>\n")
                buf.write("      </news:publication>\n")
                buf.write(f"      <news:publication_date>{html.escape(u.news.publication_date)}</news:publication_date>\n")
                buf.write(f"      <news:title>{html.escape(u.news.title)}</news:title>\n")
                buf.write("    </news:news>\n")

            buf.write("  </url>\n")

        buf.write("</urlset>\n")
        xml_out = buf.getvalue()
        byte_len = len(xml_out.encode("utf-8"))
        total = len(request.urls)

        first_loc = request.urls[0].loc if request.urls else "https://example.com"
        parsed, _ = self._parse_http_url(first_loc)
        base = f"{parsed.scheme}://{parsed.netloc}" if parsed and parsed.netloc else "https://example.com"
        robots_directive = f"Sitemap: {base}/sitemap.xml"

        return SitemapAuditGenerateResponse(
            xml_content=xml_out,
            total_entries=total,
            estimated_size_bytes=byte_len,
            is_gzip_recommended=(byte_len > self.GZIP_THRESHOLD_BYTES or total > self.GZIP_THRESHOLD_URLS),
            robots_txt_directive=robots_directive,
        )

    def _generate_index(self, request: SitemapAuditGenerateRequest) -> SitemapAuditGenerateResponse:
        """Generate XML <sitemapindex> for TASK-107 audit generate."""
        buf = io.StringIO()
        buf.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        buf.write('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')

        for sm in request.sitemaps:
            _parsed_sm, sm_err = self._parse_http_url(sm.loc)
            if sm_err:
                raise ValueError(f"Invalid sub-sitemap URL '{sm.loc}': {sm_err}")
            buf.write("  <sitemap>\n")
            buf.write(f"    <loc>{html.escape(sm.loc)}</loc>\n")
            if sm.lastmod:
                buf.write(f"    <lastmod>{html.escape(sm.lastmod)}</lastmod>\n")
            buf.write("  </sitemap>\n")

        buf.write("</sitemapindex>\n")
        xml_out = buf.getvalue()
        byte_len = len(xml_out.encode("utf-8"))
        total = len(request.sitemaps)

        first_loc = request.sitemaps[0].loc if request.sitemaps else "https://example.com"
        parsed, _ = self._parse_http_url(first_loc)
        base = f"{parsed.scheme}://{parsed.netloc}" if parsed and parsed.netloc else "https://example.com"
        robots_directive = f"Sitemap: {base}/sitemap_index.xml"

        return SitemapAuditGenerateResponse(
            xml_content=xml_out,
            total_entries=total,
            estimated_size_bytes=byte_len,
            is_gzip_recommended=(byte_len > self.GZIP_THRESHOLD_BYTES or total > self.GZIP_THRESHOLD_URLS),
            robots_txt_directive=robots_directive,
        )

    def get_standards(self) -> SitemapStandardsResponse:
        """Authoritative reference specifications for Sitemaps 0.9 and extensions."""
        return SitemapStandardsResponse(
            protocol_limits={
                "max_urls_per_sitemap": self.MAX_URLS_PER_SITEMAP,
                "max_uncompressed_file_size_bytes": self.MAX_UNCOMPRESSED_BYTES,
                "max_uncompressed_file_size_mb": 50.0,
                "max_images_per_url": self.MAX_IMAGES_PER_URL,
                "max_news_urls": self.MAX_NEWS_URLS,
                "required_encoding": "UTF-8",
                "required_entity_escapes": ["&amp;", "&apos;", "&quot;", "&lt;", "&gt;"],
            },
            extension_schemas={
                "image_namespace": self.NS_IMAGE,
                "video_namespace": self.NS_VIDEO,
                "news_namespace": self.NS_NEWS,
                "xhtml_hreflang_namespace": self.NS_XHTML,
                "video_required_fields": ["thumbnail_loc", "title", "description", "content_loc or player_loc"],
                "video_max_duration_seconds": 28800,
                "news_publication_window_hours": 48,
            },
            w3c_datetime_rules={
                "valid_formats": [
                    "YYYY-MM-DD",
                    "YYYY-MM-DDThh:mm:ss+TZD",
                    "YYYY-MM-DDThh:mm:ssZ",
                ],
                "future_timestamps_allowed": False,
                "importance": "Google prioritizes crawl scheduling based on authentic lastmod timestamps.",
            },
            canonical_guidelines=[
                "Submit only 200 OK canonical URLs in sitemaps.",
                "Never submit 301, 302 redirects, 404, or 410 URLs in sitemaps.",
                "Never submit pages containing 'noindex' meta robots or X-Robots-Tag.",
                "Ensure all sitemap URLs are allowed by robots.txt.",
                "Maintain clean sitemap indexes referencing compressed .xml.gz files for large websites.",
            ],
            compression_rules={
                "supported_formats": ["gzip (.xml.gz)"],
                "content_type": "application/xml; charset=utf-8",
                "content_encoding": "gzip",
                "recommended_threshold_urls": self.GZIP_THRESHOLD_URLS,
                "recommended_threshold_bytes": self.GZIP_THRESHOLD_BYTES,
            },
        )

    @staticmethod
    def _score_to_status(score: float) -> str:
        if score >= 85.0:
            return "OPTIMAL"
        elif score >= 70.0:
            return "ACCEPTABLE"
        elif score >= 50.0:
            return "DEGRADED"
        return "CRITICAL"
