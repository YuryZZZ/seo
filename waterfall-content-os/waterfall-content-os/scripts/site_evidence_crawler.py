#!/usr/bin/env python3
"""403-Resilient Site Evidence Crawler & Local File Drop Ingestor (TASK-268).

Stdlib-only module that ingests structured website page records for per-site
first-party evidence extraction (feeding `evidence_interview_engine.py` and
`L4-904` proof grounding) in BOTH modes:
  1. `ingest_local_site_files(paths, site_url="")`:
     100% offline ingestion of local HTML, Markdown, TXT, or JSON files and
     directories dropped by the user (the primary fallback whenever target sites
     return HTTP 403 / Cloudflare challenges).
  2. `crawl_site_pages(site_url, max_pages=8, timeout_seconds=8.0, fetcher=None)`:
     SSRF-guarded, polite crawler prioritizing `/`, `/about`, `/services`,
     `/case-studies`, `/pricing`, `/reviews`, `/contact`; catches HTTP
     403/401/429/WAF challenges and timeouts cleanly, returning `blocked=True`,
     `blocked_reason`, and an actionable `fallback_hint` instead of crashing.

Safety guarantees:
  - Standard library only (Python 3.10+).
  - Strict RFC-8259 JSON (`allow_nan=False` on output, `parse_constant` rejection on input).
  - All `urlparse()` / `.port` accesses wrapped in `try/except ValueError`.
  - Timezone-aware UTC ISO-8601 timestamps (`datetime.now(timezone.utc)`).
  - Zero GCP / zero paid APIs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html.parser import HTMLParser
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
from typing import Any, Callable, Mapping, Sequence
import urllib.error
from urllib.parse import urljoin, urlparse, urlunparse
import urllib.request

SCHEMA_VERSION = "site_evidence_crawler_v1"

PAGE_ROLES: tuple[str, ...] = (
    "home",
    "about",
    "service",
    "case_study",
    "pricing",
    "reviews",
    "contact",
    "other",
)

SUPPORTED_LOCAL_EXTENSIONS: frozenset[str] = frozenset(
    {".html", ".htm", ".md", ".markdown", ".txt", ".json"}
)

PRIORITY_SEED_PATHS: tuple[str, ...] = (
    "/",
    "/about",
    "/about-us",
    "/services",
    "/case-studies",
    "/pricing",
    "/reviews",
    "/testimonials",
    "/contact",
)

DEFAULT_MAX_PAGES = 8
MAX_ALLOWED_PAGES = 30
DEFAULT_TIMEOUT_SECONDS = 8.0
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_HEADINGS = 60
MAX_TEXT_BLOCKS = 80
MAX_TEXT_BLOCK_CHARS = 1200
MAX_URL_LENGTH = 2048
MAX_REDIRECTS = 3

FALLBACK_HINT = (
    "Target site blocked automated fetching (HTTP 403/401/429 or WAF challenge). "
    "Save key pages (About, Services, Case Studies, Pricing, Reviews) locally as "
    "HTML, Markdown, TXT, or JSON files and pass them to ingest_local_site_files() "
    "or Waterfall Studio's Local File Drop."
)

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata",
    }
)

_CLOUDFLARE_WAF_MARKERS: tuple[str, ...] = (
    "cf-browser-verification",
    "attention required! | cloudflare",
    "just a moment...",
    "checking your browser before accessing",
    "enable javascript and cookies to continue",
    "cf-turnstile",
    "access denied | cloudflare",
    "ddos protection by cloudflare",
    "perimeterx",
    "akamai ghost",
)

_IGNORED_HTML_TAGS: frozenset[str] = frozenset(
    {"script", "style", "noscript", "template", "svg", "iframe"}
)

_HEADING_TAGS: frozenset[str] = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})

_TEXT_BLOCK_TAGS: frozenset[str] = frozenset(
    {"p", "li", "blockquote", "td", "th", "dd", "figcaption"}
)

_ROLE_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "case_study",
        (
            "case-stud",
            "case_stud",
            "case stud",
            "portfolio",
            "project-result",
            "client-stor",
            "success-stor",
            "our-work",
            "featured-work",
            "/projects",
            "/work",
        ),
    ),
    (
        "pricing",
        (
            "pricing",
            "price",
            "prices",
            "fees",
            "fee-structure",
            "cost",
            "costs",
            "tariff",
            "plans",
            "packages",
            "rates",
        ),
    ),
    (
        "reviews",
        (
            "review",
            "reviews",
            "testimonial",
            "testimonials",
            "rating",
            "ratings",
            "feedback",
            "trustpilot",
            "client-feedback",
        ),
    ),
    (
        "contact",
        (
            "contact",
            "get-in-touch",
            "book-a-call",
            "enquir",
            "inquir",
            "offices",
            "locations",
        ),
    ),
    (
        "about",
        (
            "about",
            "who-we-are",
            "our-story",
            "our-team",
            "/team",
            "leadership",
            "company",
            "credentials",
            "accreditation",
            "chartered",
        ),
    ),
    (
        "service",
        (
            "service",
            "services",
            "solution",
            "solutions",
            "practice",
            "adjudication",
            "consulting",
            "capabilit",
            "expertise",
            "specialis",
            "product",
            "products",
            "quantity-surveying",
        ),
    ),
)

_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.DOTALL)
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_WHITESPACE_RE = re.compile(r"\s+")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _clean_text(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", (value or "")).strip()


def _strict_json_loads(raw: str) -> Any:
    """Parse JSON strictly per RFC-8259, rejecting NaN/Infinity/-Infinity."""
    def _reject_constant(token: str) -> Any:
        raise ValueError(f"Non-finite JSON constant rejected: {token!r}")

    return json.loads(raw, parse_constant=_reject_constant)


def _has_control_chars(value: str) -> bool:
    return bool(_CTRL_CHAR_RE.search(value))


def _validate_url_syntax(raw_url: str) -> tuple[bool, str, str]:
    """Validate and normalize an HTTP(S) URL safely without raising ValueError.

    Returns `(ok, normalized_url, error_message)`.
    """
    if not isinstance(raw_url, str):
        return False, "", "URL must be a string"
    cleaned = raw_url.strip()
    if not cleaned:
        return False, "", "URL must not be empty"
    if len(cleaned) > MAX_URL_LENGTH:
        return False, "", f"URL exceeds maximum length ({MAX_URL_LENGTH})"
    if _has_control_chars(cleaned):
        return False, "", "URL must not contain control characters or null bytes"

    try:
        parsed = urlparse(cleaned)
        port = parsed.port
    except ValueError as exc:
        return False, "", f"Malformed URL: {exc}"

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return False, "", f"Unsupported URL scheme {scheme!r}; only http and https are allowed"
    if parsed.username is not None or parsed.password is not None:
        return False, "", "URL must not contain embedded userinfo credentials"
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False, "", "URL must include a non-empty hostname"
    if port is not None and not (1 <= port <= 65535):
        return False, "", f"URL port out of range: {port}"

    netloc = hostname
    if ":" in hostname and not hostname.startswith("["):
        netloc = f"[{hostname}]"
    if port is not None and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{netloc}:{port}"
    path = parsed.path or "/"
    normalized = urlunparse((scheme, netloc, path, "", parsed.query, ""))
    return True, normalized, ""


def is_private_or_restricted_ip(ip_str: str) -> bool:
    """Return True if the IP address is loopback, private, link-local, multicast, reserved, or unspecified."""
    try:
        addr = ipaddress.ip_address(ip_str.strip("[]"))
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_public_crawl_url(raw_url: str, *, resolve_dns: bool = True) -> tuple[bool, str, str]:
    """Validate URL syntax AND block SSRF targets (localhost, private/link-local/metadata IPs).

    Returns `(ok, normalized_url, error_message)`.
    """
    ok, normalized, err = _validate_url_syntax(raw_url)
    if not ok:
        return False, "", err

    try:
        parsed = urlparse(normalized)
        hostname = (parsed.hostname or "").strip().lower()
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        return False, "", f"Malformed URL: {exc}"

    if (
        hostname in _BLOCKED_HOSTNAMES
        or hostname.endswith(".localhost")
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
    ):
        return False, "", f"SSRF blocked: restricted hostname {hostname!r}"

    # Literal IP check
    try:
        ipaddress.ip_address(hostname.strip("[]"))
        is_literal_ip = True
    except ValueError:
        is_literal_ip = False

    if is_literal_ip:
        if is_private_or_restricted_ip(hostname):
            return False, "", f"SSRF blocked: non-public IP address {hostname!r}"
        return True, normalized, ""

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            return False, "", f"DNS resolution failed for {hostname!r}: {exc}"
        resolved_ips = [info[4][0] for info in infos if info and len(info) >= 5 and info[4]]
        if not resolved_ips:
            return False, "", f"DNS resolution returned no addresses for {hostname!r}"
        for ip_val in resolved_ips:
            if is_private_or_restricted_ip(str(ip_val)):
                return False, "", f"SSRF blocked: {hostname!r} resolved to non-public IP {ip_val!r}"

    return True, normalized, ""


def infer_page_role(
    url: str = "",
    title: str = "",
    headings: Sequence[str] = (),
    rel_path: str = "",
) -> str:
    """Deterministically infer a page's evidence role from URL path, file path, title, and headings."""
    path_segment = ""
    if url:
        try:
            parsed = urlparse(url)
            path_segment = (parsed.path or "").lower()
        except ValueError:
            path_segment = url.lower()

    path_haystack = f"{path_segment} {(rel_path or '').replace(chr(92), '/').lower()}"
    title_haystack = (title or "").lower()
    headings_haystack = " ".join(str(h) for h in headings[:15]).lower()

    path_scores: dict[str, int] = {role: 0 for role in PAGE_ROLES}
    scores: dict[str, int] = {role: 0 for role in PAGE_ROLES}
    for role, tokens in _ROLE_PATTERNS:
        for tok in tokens:
            if tok in path_haystack:
                path_scores[role] += 6
                scores[role] += 6
            if tok in title_haystack:
                scores[role] += 3
            if tok in headings_haystack:
                scores[role] += 1

    norm_path = path_segment.strip("/")
    rel_name = Path(rel_path).stem.lower() if rel_path else ""
    is_home_path = (
        (bool(url) and norm_path in ("", "index", "index.html", "index.htm", "home"))
        or rel_name in ("index", "home")
    )
    if is_home_path and max(path_scores.values()) == 0:
        return "home"

    best_role = max(
        (r for r in PAGE_ROLES if r not in ("home", "other")),
        key=lambda r: scores[r],
    )
    if scores[best_role] > 0:
        return best_role
    return "other"


class _EvidenceHTMLParser(HTMLParser):
    """Stdlib HTML parser extracting title, meta description, canonical, headings, text blocks, JSON-LD, and links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.meta_description: str = ""
        self.og_description: str = ""
        self.canonical_url: str = ""
        self.headings: list[str] = []
        self.text_blocks: list[str] = []
        self.json_ld_raw: list[str] = []
        self.links: list[str] = []

        self._in_title = False
        self._ignored_depth = 0
        self._in_json_ld = False
        self._json_ld_buf: list[str] = []
        self._current_heading: list[str] | None = None
        self._current_block: list[str] | None = None
        self._fallback_text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}

        if t == "script":
            stype = attr_map.get("type", "").lower().split(";", 1)[0].strip()
            if stype == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_buf = []
                return
            self._ignored_depth += 1
            return

        if t in _IGNORED_HTML_TAGS:
            self._ignored_depth += 1
            return

        if self._ignored_depth > 0:
            return

        if t == "title":
            self._in_title = True
        elif t == "meta":
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            content = attr_map.get("content", "")
            if name == "description" and content and not self.meta_description:
                self.meta_description = _clean_text(content)
            elif prop == "og:description" and content and not self.og_description:
                self.og_description = _clean_text(content)
        elif t == "link":
            rel = attr_map.get("rel", "").lower().split()
            href = attr_map.get("href", "")
            if "canonical" in rel and href and not self.canonical_url:
                self.canonical_url = href
        elif t == "a":
            href = attr_map.get("href", "")
            if href:
                self.links.append(href)
        elif t in _HEADING_TAGS:
            self._current_heading = []
        elif t in _TEXT_BLOCK_TAGS:
            self._current_block = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script" and self._in_json_ld:
            self._in_json_ld = False
            raw = "".join(self._json_ld_buf).strip()
            if raw:
                self.json_ld_raw.append(raw)
            self._json_ld_buf = []
            return

        if t in _IGNORED_HTML_TAGS:
            if self._ignored_depth > 0:
                self._ignored_depth -= 1
            return

        if self._ignored_depth > 0:
            return

        if t == "title":
            self._in_title = False
        elif t in _HEADING_TAGS and self._current_heading is not None:
            txt = _clean_text(" ".join(self._current_heading))
            if txt and len(self.headings) < MAX_HEADINGS:
                self.headings.append(txt)
            self._current_heading = None
        elif t in _TEXT_BLOCK_TAGS and self._current_block is not None:
            txt = _clean_text(" ".join(self._current_block))
            if len(txt) >= 8 and len(self.text_blocks) < MAX_TEXT_BLOCKS:
                self.text_blocks.append(txt[:MAX_TEXT_BLOCK_CHARS])
            self._current_block = None

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_buf.append(data)
            return
        if self._ignored_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._current_heading is not None:
            self._current_heading.append(data)
        if self._current_block is not None:
            self._current_block.append(data)
        else:
            cleaned = _clean_text(data)
            if len(cleaned) >= 12 and len(self._fallback_text_parts) < MAX_TEXT_BLOCKS:
                self._fallback_text_parts.append(cleaned[:MAX_TEXT_BLOCK_CHARS])


def _dedupe_preserve_order(items: Sequence[str], limit: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        s = _clean_text(str(raw))
        if not s:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s[:MAX_TEXT_BLOCK_CHARS])
        if len(out) >= limit:
            break
    return out


def _parse_json_ld_blocks(raw_blocks: Sequence[str]) -> list[dict[str, Any]]:
    parsed_items: list[dict[str, Any]] = []
    for raw in raw_blocks:
        try:
            obj = _strict_json_loads(raw)
        except (ValueError, TypeError):
            continue
        if isinstance(obj, dict):
            parsed_items.append(obj)
        elif isinstance(obj, list):
            for entry in obj:
                if isinstance(entry, dict):
                    parsed_items.append(entry)
    return parsed_items


def extract_page_record_from_html(
    html_text: str,
    *,
    url: str = "",
    rel_path: str = "",
    source_file: str = "",
) -> tuple[dict[str, Any], list[str]]:
    """Parse HTML into a canonical structured page record + discovered href links."""
    parser = _EvidenceHTMLParser()
    parser.feed(html_text or "")
    parser.close()

    title = _clean_text(" ".join(parser.title_parts))
    headings = _dedupe_preserve_order(parser.headings, MAX_HEADINGS)
    if not title and headings:
        title = headings[0]
    if not title and rel_path:
        title = Path(rel_path).stem.replace("-", " ").replace("_", " ").strip().title()

    blocks = _dedupe_preserve_order(parser.text_blocks, MAX_TEXT_BLOCKS)
    if not blocks:
        blocks = _dedupe_preserve_order(parser._fallback_text_parts, MAX_TEXT_BLOCKS)

    json_ld = _parse_json_ld_blocks(parser.json_ld_raw)
    meta_desc = parser.meta_description or parser.og_description

    effective_url = url
    if parser.canonical_url:
        can_ok, can_norm, _ = _validate_url_syntax(parser.canonical_url)
        if can_ok:
            effective_url = can_norm
        elif url:
            joined = urljoin(url, parser.canonical_url)
            j_ok, j_norm, _ = _validate_url_syntax(joined)
            if j_ok:
                effective_url = j_norm

    page_role = infer_page_role(
        url=effective_url,
        title=title,
        headings=headings,
        rel_path=rel_path,
    )
    record: dict[str, Any] = {
        "url": effective_url,
        "title": title,
        "meta_description": meta_desc,
        "headings": headings,
        "text_blocks": blocks,
        "json_ld": json_ld,
        "page_role": page_role,
    }
    if source_file:
        record["source_file"] = source_file
    return record, parser.links


def extract_page_record_from_markdown(
    md_text: str,
    *,
    url: str = "",
    rel_path: str = "",
    source_file: str = "",
) -> dict[str, Any]:
    """Parse Markdown into a canonical structured page record."""
    body = md_text or ""
    fm_title = ""
    fm_desc = ""
    fm_url = ""

    fm_match = _FRONTMATTER_RE.match(body)
    if fm_match:
        fm_block = fm_match.group(1)
        body = body[fm_match.end():]
        for line in fm_block.splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            key = k.strip().lower()
            val = v.strip().strip('"').strip("'")
            if key == "title" and not fm_title:
                fm_title = val
            elif key in ("description", "meta_description") and not fm_desc:
                fm_desc = val
            elif key in ("url", "canonical", "canonical_url") and not fm_url:
                fm_url = val

    headings: list[str] = []
    paragraphs: list[str] = []
    current_para: list[str] = []
    json_ld_raw: list[str] = []
    in_fence = False
    fence_lang = ""
    fence_buf: list[str] = []

    def _flush_para() -> None:
        if current_para:
            joined = _clean_text(" ".join(current_para))
            if len(joined) >= 8:
                paragraphs.append(joined)
            current_para.clear()

    for line in body.splitlines():
        if _FENCE_RE.match(line):
            if not in_fence:
                _flush_para()
                in_fence = True
                fence_lang = line.strip().lstrip("`~").strip().lower()
                fence_buf = []
            else:
                if fence_lang in ("json", "ld+json", "application/ld+json"):
                    raw_block = "\n".join(fence_buf).strip()
                    if "@context" in raw_block or "@type" in raw_block:
                        json_ld_raw.append(raw_block)
                in_fence = False
                fence_lang = ""
                fence_buf = []
            continue
        if in_fence:
            fence_buf.append(line)
            continue

        h_match = _MD_HEADING_RE.match(line.strip())
        if h_match:
            _flush_para()
            headings.append(_clean_text(h_match.group(2)))
            continue

        stripped = line.strip()
        if not stripped:
            _flush_para()
            continue

        cleaned_line = re.sub(r"^[-*+]\s+", "", stripped)
        cleaned_line = re.sub(r"^\d+\.\s+", "", cleaned_line)
        current_para.append(cleaned_line)

    _flush_para()

    dedup_headings = _dedupe_preserve_order(headings, MAX_HEADINGS)
    title = fm_title or (dedup_headings[0] if dedup_headings else "")
    if not title and rel_path:
        title = Path(rel_path).stem.replace("-", " ").replace("_", " ").strip().title()

    effective_url = url
    if fm_url:
        ok, norm, _ = _validate_url_syntax(fm_url)
        if ok:
            effective_url = norm

    page_role = infer_page_role(
        url=effective_url,
        title=title,
        headings=dedup_headings,
        rel_path=rel_path,
    )
    record: dict[str, Any] = {
        "url": effective_url,
        "title": title,
        "meta_description": fm_desc,
        "headings": dedup_headings,
        "text_blocks": _dedupe_preserve_order(paragraphs, MAX_TEXT_BLOCKS),
        "json_ld": _parse_json_ld_blocks(json_ld_raw),
        "page_role": page_role,
    }
    if source_file:
        record["source_file"] = source_file
    return record


def extract_page_record_from_txt(
    txt_content: str,
    *,
    url: str = "",
    rel_path: str = "",
    source_file: str = "",
) -> dict[str, Any]:
    """Parse plain text into a canonical structured page record."""
    raw_paras = re.split(r"\r?\n\s*\r?\n", txt_content or "")
    blocks = _dedupe_preserve_order(
        [p for p in raw_paras if len(_clean_text(p)) >= 4],
        MAX_TEXT_BLOCKS,
    )
    title = ""
    if blocks and len(blocks[0]) <= 120:
        title = blocks[0]
    if not title and rel_path:
        title = Path(rel_path).stem.replace("-", " ").replace("_", " ").strip().title()

    page_role = infer_page_role(url=url, title=title, headings=(), rel_path=rel_path)
    record: dict[str, Any] = {
        "url": url,
        "title": title,
        "meta_description": "",
        "headings": [],
        "text_blocks": blocks,
        "json_ld": [],
        "page_role": page_role,
    }
    if source_file:
        record["source_file"] = source_file
    return record


def _normalize_json_page_dict(
    item: Mapping[str, Any],
    *,
    default_url: str = "",
    rel_path: str = "",
    source_file: str = "",
) -> dict[str, Any]:
    raw_url = str(item.get("url") or default_url or "").strip()
    effective_url = default_url
    if raw_url:
        ok, norm, _ = _validate_url_syntax(raw_url)
        effective_url = norm if ok else raw_url

    title = _clean_text(str(item.get("title") or item.get("name") or ""))
    meta_desc = _clean_text(str(item.get("meta_description") or item.get("description") or ""))

    raw_headings = item.get("headings")
    headings_list: list[str] = []
    if isinstance(raw_headings, list):
        for h in raw_headings:
            if isinstance(h, str):
                headings_list.append(h)
            elif isinstance(h, dict) and h.get("text"):
                headings_list.append(str(h["text"]))
    headings = _dedupe_preserve_order(headings_list, MAX_HEADINGS)

    raw_blocks = item.get("text_blocks")
    blocks_list: list[str] = []
    if isinstance(raw_blocks, list):
        blocks_list.extend(str(b) for b in raw_blocks if isinstance(b, (str, int, float)))
    for text_key in ("text", "content", "body", "summary"):
        val = item.get(text_key)
        if isinstance(val, str) and val.strip():
            blocks_list.append(val)
    if not blocks_list:
        # Fallback: flatten string values from generic JSON snapshot dicts
        for k, v in item.items():
            if k in ("url", "title", "meta_description", "page_role", "source_file"):
                continue
            if isinstance(v, str) and len(v.strip()) >= 8:
                blocks_list.append(f"{k}: {v.strip()}")
            elif isinstance(v, list):
                for sub in v:
                    if isinstance(sub, str) and len(sub.strip()) >= 8:
                        blocks_list.append(sub.strip())
                    elif isinstance(sub, dict):
                        parts = [
                            f"{sk}: {sv}"
                            for sk, sv in sub.items()
                            if isinstance(sv, (str, int, float)) and str(sv).strip()
                        ]
                        if parts:
                            blocks_list.append("; ".join(parts))

    blocks = _dedupe_preserve_order(blocks_list, MAX_TEXT_BLOCKS)

    raw_json_ld = item.get("json_ld")
    json_ld: list[dict[str, Any]] = []
    if isinstance(raw_json_ld, dict):
        json_ld = [raw_json_ld]
    elif isinstance(raw_json_ld, list):
        json_ld = [x for x in raw_json_ld if isinstance(x, dict)]

    raw_role = str(item.get("page_role") or "").strip().lower()
    if raw_role in PAGE_ROLES:
        page_role = raw_role
    else:
        page_role = infer_page_role(
            url=effective_url,
            title=title,
            headings=headings,
            rel_path=rel_path,
        )

    if not title and headings:
        title = headings[0]
    if not title and rel_path:
        title = Path(rel_path).stem.replace("-", " ").replace("_", " ").strip().title()

    record: dict[str, Any] = {
        "url": effective_url,
        "title": title,
        "meta_description": meta_desc,
        "headings": headings,
        "text_blocks": blocks,
        "json_ld": json_ld,
        "page_role": page_role,
    }
    if source_file:
        record["source_file"] = source_file
    return record


def _build_local_page_url(site_url: str, rel_path: str) -> str:
    clean_rel = (rel_path or "").replace("\\", "/").lstrip("/")
    stem_path = re.sub(r"\.(html?|md|markdown|txt|json)$", "", clean_rel, flags=re.IGNORECASE)
    if stem_path.lower() in ("index", "home", ""):
        web_path = "/"
    else:
        web_path = "/" + stem_path.lstrip("/")
    if site_url:
        ok, norm_base, _ = _validate_url_syntax(site_url)
        if ok:
            return urljoin(norm_base.rstrip("/") + "/", web_path.lstrip("/"))
    return f"local://{clean_rel or 'page'}"


def ingest_local_site_files(
    paths: Sequence[str | os.PathLike[str]],
    site_url: str = "",
) -> dict[str, Any]:
    """Ingest local HTML, Markdown, TXT, or JSON files/directories into structured page records."""
    normalized_site_url = ""
    errors: list[str] = []

    if site_url and str(site_url).strip():
        ok_url, norm_url, url_err = _validate_url_syntax(str(site_url))
        if ok_url:
            normalized_site_url = norm_url
        else:
            errors.append(f"Invalid site_url {site_url!r}: {url_err}")

    if not paths:
        errors.append("No local file or directory paths provided")

    discovered_files: list[tuple[Path, str]] = []
    seen_resolved: set[Path] = set()

    for raw in paths:
        raw_str = os.fspath(raw) if isinstance(raw, (str, os.PathLike)) else ""
        if not isinstance(raw_str, str) or not raw_str.strip():
            errors.append(f"Invalid empty path: {raw!r}")
            continue
        if _has_control_chars(raw_str):
            errors.append(f"Rejected path with control characters or null bytes: {raw_str!r}")
            continue

        candidate = Path(raw_str)
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            errors.append(f"Cannot resolve path {raw_str!r}: {exc}")
            continue

        if not resolved.exists():
            errors.append(f"Path not found: {raw_str}")
            continue

        if resolved.is_file():
            ext = resolved.suffix.lower()
            if ext not in SUPPORTED_LOCAL_EXTENSIONS:
                errors.append(f"Unsupported file extension {ext!r} for {resolved.name}")
                continue
            if resolved not in seen_resolved:
                seen_resolved.add(resolved)
                discovered_files.append((resolved, resolved.name))
        elif resolved.is_dir():
            for child in sorted(resolved.rglob("*")):
                if not child.is_file():
                    continue
                if child.suffix.lower() not in SUPPORTED_LOCAL_EXTENSIONS:
                    continue
                try:
                    c_res = child.resolve()
                except OSError:
                    continue
                if c_res in seen_resolved:
                    continue
                seen_resolved.add(c_res)
                rel = child.relative_to(resolved).as_posix()
                discovered_files.append((c_res, rel))
        else:
            errors.append(f"Unsupported path type: {raw_str}")

    pages: list[dict[str, Any]] = []
    for file_path, rel_label in discovered_files:
        try:
            size = file_path.stat().st_size
        except OSError as exc:
            errors.append(f"Cannot stat {rel_label}: {exc}")
            continue
        if size > MAX_FILE_BYTES:
            errors.append(f"Skipped oversized file {rel_label} ({size} bytes > {MAX_FILE_BYTES})")
            continue
        try:
            raw_text = file_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"Failed reading UTF-8 file {rel_label}: {exc}")
            continue

        ext = file_path.suffix.lower()
        default_url = _build_local_page_url(normalized_site_url, rel_label)
        if ext in (".html", ".htm"):
            rec, _ = extract_page_record_from_html(
                raw_text,
                url=default_url,
                rel_path=rel_label,
                source_file=rel_label,
            )
            pages.append(rec)
        elif ext in (".md", ".markdown"):
            rec = extract_page_record_from_markdown(
                raw_text,
                url=default_url,
                rel_path=rel_label,
                source_file=rel_label,
            )
            pages.append(rec)
        elif ext == ".txt":
            rec = extract_page_record_from_txt(
                raw_text,
                url=default_url,
                rel_path=rel_label,
                source_file=rel_label,
            )
            pages.append(rec)
        elif ext == ".json":
            try:
                parsed_json = _strict_json_loads(raw_text)
            except (ValueError, TypeError) as exc:
                errors.append(f"Invalid strict JSON in {rel_label}: {exc}")
                continue
            if isinstance(parsed_json, dict) and isinstance(parsed_json.get("pages"), list):
                for idx, entry in enumerate(parsed_json["pages"]):
                    if isinstance(entry, dict):
                        pages.append(
                            _normalize_json_page_dict(
                                entry,
                                default_url=default_url,
                                rel_path=f"{rel_label}#{idx}",
                                source_file=rel_label,
                            )
                        )
            elif isinstance(parsed_json, list):
                for idx, entry in enumerate(parsed_json):
                    if isinstance(entry, dict):
                        pages.append(
                            _normalize_json_page_dict(
                                entry,
                                default_url=default_url,
                                rel_path=f"{rel_label}#{idx}",
                                source_file=rel_label,
                            )
                        )
            elif isinstance(parsed_json, dict):
                pages.append(
                    _normalize_json_page_dict(
                        parsed_json,
                        default_url=default_url,
                        rel_path=rel_label,
                        source_file=rel_label,
                    )
                )
            else:
                errors.append(f"JSON file {rel_label} must contain an object or list of page objects")

    roles_discovered = sorted({str(p.get("page_role") or "other") for p in pages})
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "local_file_drop",
        "ok": len(pages) > 0 and not any("Invalid site_url" in e for e in errors),
        "site_url": normalized_site_url,
        "pages": pages,
        "page_count": len(pages),
        "roles_discovered": roles_discovered,
        "errors": errors,
        "ingested_at_utc": _utc_now_iso(),
        "zero_gcp": True,
    }


class _SafeNoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Disable automatic redirects so every redirect hop is SSRF-validated explicitly."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def _default_ssrf_safe_fetcher(url: str, timeout: float) -> tuple[int, dict[str, str], str]:
    """Fetch a public HTTP(S) URL with explicit per-hop SSRF validation."""
    opener = urllib.request.build_opener(_SafeNoRedirectHandler())
    current_url = url

    for _ in range(MAX_REDIRECTS + 1):
        ok, norm_url, err = validate_public_crawl_url(current_url, resolve_dns=True)
        if not ok:
            raise ValueError(err)

        req = urllib.request.Request(
            norm_url,
            headers={
                "User-Agent": "WaterfallSiteEvidenceCrawler/1.0 (+local-pc)",
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
            },
            method="GET",
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200))
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                raw_bytes = resp.read(MAX_FILE_BYTES + 1)
                if len(raw_bytes) > MAX_FILE_BYTES:
                    raw_bytes = raw_bytes[:MAX_FILE_BYTES]
                text = raw_bytes.decode("utf-8", errors="replace")
                return status, hdrs, text
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
            location = hdrs.get("location", "").strip()
            if status in (301, 302, 303, 307, 308) and location:
                current_url = urljoin(norm_url, location)
                continue
            try:
                body_bytes = exc.read(65536)
                body_text = body_bytes.decode("utf-8", errors="replace")
            except Exception:
                body_text = ""
            return status, hdrs, body_text

    raise ValueError(f"Too many redirects (>{MAX_REDIRECTS}) while fetching {url}")


def _is_waf_or_block_response(status: int, headers: Mapping[str, str], body: str) -> tuple[bool, str]:
    if status in (401, 403, 429):
        server_hdr = str(headers.get("server") or "").lower()
        cf_ray = headers.get("cf-ray") or headers.get("cf-mitigated")
        if cf_ray or "cloudflare" in server_hdr:
            return True, f"HTTP {status} (Cloudflare/WAF blocked)"
        return True, f"HTTP {status} (Access blocked by target server)"

    low_body = (body or "").lower()
    if status in (200, 403, 503):
        for marker in _CLOUDFLARE_WAF_MARKERS:
            if marker in low_body:
                return True, f"HTTP {status} WAF/Cloudflare browser challenge detected ({marker})"
    return False, ""


def _same_origin_priority_links(
    base_url: str,
    discovered_hrefs: Sequence[str],
) -> list[str]:
    """Select clean same-origin links ordered by high-value evidence role priority."""
    try:
        base_parsed = urlparse(base_url)
        base_origin = (base_parsed.scheme.lower(), (base_parsed.hostname or "").lower(), base_parsed.port)
    except ValueError:
        return []

    priority_rank = {
        "about": 1,
        "service": 2,
        "case_study": 3,
        "pricing": 4,
        "reviews": 5,
        "contact": 6,
        "home": 7,
        "other": 99,
    }
    scored: list[tuple[int, str]] = []
    seen: set[str] = {base_url}

    for href in discovered_hrefs:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        joined = urljoin(base_url, href)
        ok, norm, _ = _validate_url_syntax(joined)
        if not ok or norm in seen:
            continue
        try:
            p = urlparse(norm)
            origin = (p.scheme.lower(), (p.hostname or "").lower(), p.port)
        except ValueError:
            continue
        if origin != base_origin:
            continue
        if re.search(r"\.(png|jpe?g|gif|webp|svg|ico|pdf|zip|css|js|xml|mp4|mp3)$", p.path, re.IGNORECASE):
            continue
        role = infer_page_role(url=norm)
        rank = priority_rank.get(role, 99)
        if rank < 99:
            seen.add(norm)
            scored.append((rank, norm))

    scored.sort(key=lambda item: (item[0], len(item[1]), item[1]))
    return [url for _, url in scored]


def crawl_site_pages(
    site_url: str,
    max_pages: int = DEFAULT_MAX_PAGES,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    fetcher: Callable[[str, float], tuple[int, Mapping[str, str], str]] | None = None,
) -> dict[str, Any]:
    """Politely crawl high-value evidence pages with SSRF guards and graceful 403/WAF handling."""
    errors: list[str] = []
    attempted_urls: list[str] = []
    pages: list[dict[str, Any]] = []
    blocked = False
    blocked_reason = ""

    if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
        max_pages = DEFAULT_MAX_PAGES
    effective_max_pages = min(max_pages, MAX_ALLOWED_PAGES)

    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(float(timeout_seconds))
        or float(timeout_seconds) <= 0
    ):
        timeout_seconds = DEFAULT_TIMEOUT_SECONDS
    effective_timeout = min(float(timeout_seconds), 30.0)

    if fetcher is None:
        ok_url, norm_site_url, url_err = validate_public_crawl_url(site_url, resolve_dns=True)
    else:
        ok_url, norm_site_url, url_err = _validate_url_syntax(site_url)

    if not ok_url:
        return {
            "schema_version": SCHEMA_VERSION,
            "mode": "web_crawl",
            "ok": False,
            "site_url": str(site_url or ""),
            "blocked": False,
            "blocked_reason": "",
            "fallback_hint": FALLBACK_HINT,
            "pages": [],
            "page_count": 0,
            "roles_discovered": [],
            "attempted_urls": [],
            "errors": [url_err],
            "crawled_at_utc": _utc_now_iso(),
            "zero_gcp": True,
        }

    try:
        parsed_root = urlparse(norm_site_url)
        root_origin_url = urlunparse((parsed_root.scheme, parsed_root.netloc, "/", "", "", ""))
    except ValueError as exc:
        return {
            "schema_version": SCHEMA_VERSION,
            "mode": "web_crawl",
            "ok": False,
            "site_url": norm_site_url,
            "blocked": False,
            "blocked_reason": "",
            "fallback_hint": FALLBACK_HINT,
            "pages": [],
            "page_count": 0,
            "roles_discovered": [],
            "attempted_urls": [],
            "errors": [f"Malformed site URL: {exc}"],
            "crawled_at_utc": _utc_now_iso(),
            "zero_gcp": True,
        }

    active_fetcher = _default_ssrf_safe_fetcher if fetcher is None else fetcher

    # Build initial frontier: requested URL first, then high-value evidence seed paths
    frontier: list[str] = [norm_site_url]
    seen_frontier: set[str] = {norm_site_url}
    for seed_path in PRIORITY_SEED_PATHS:
        seed_url = urljoin(root_origin_url, seed_path.lstrip("/"))
        ok_seed, norm_seed, _ = _validate_url_syntax(seed_url)
        if ok_seed and norm_seed not in seen_frontier:
            seen_frontier.add(norm_seed)
            frontier.append(norm_seed)

    visited: set[str] = set()
    idx = 0
    while idx < len(frontier) and len(pages) < effective_max_pages and len(attempted_urls) < effective_max_pages * 2:
        target_url = frontier[idx]
        idx += 1
        if target_url in visited:
            continue
        visited.add(target_url)
        attempted_urls.append(target_url)

        try:
            status_code, raw_headers, body_text = active_fetcher(target_url, effective_timeout)
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            reason = f"Network/timeout error on {target_url}: {exc}"
            errors.append(reason)
            if len(attempted_urls) == 1:
                blocked = True
                blocked_reason = reason
                break
            continue
        except ValueError as exc:
            errors.append(f"Blocked URL {target_url}: {exc}")
            continue
        except Exception as exc:
            errors.append(f"Unexpected fetch error on {target_url}: {type(exc).__name__}: {exc}")
            continue

        norm_headers = {str(k).lower(): str(v) for k, v in (raw_headers or {}).items()}
        is_blocked, reason = _is_waf_or_block_response(int(status_code), norm_headers, body_text or "")
        if is_blocked:
            blocked = True
            if not blocked_reason:
                blocked_reason = f"{reason} at {target_url}"
            errors.append(f"{reason} at {target_url}")
            # Be polite: if the landing page itself is blocked, stop crawling immediately
            if len(pages) == 0 and len(attempted_urls) == 1:
                break
            continue

        if int(status_code) != 200:
            if int(status_code) != 404:
                errors.append(f"HTTP {status_code} on {target_url}")
            continue

        ctype = norm_headers.get("content-type", "text/html").lower()
        if "json" in ctype:
            try:
                parsed_json = _strict_json_loads(body_text or "")
                if isinstance(parsed_json, dict):
                    pages.append(_normalize_json_page_dict(parsed_json, default_url=target_url))
            except (ValueError, TypeError) as exc:
                errors.append(f"Invalid strict JSON response from {target_url}: {exc}")
            continue

        if "text/plain" in ctype or "text/markdown" in ctype:
            pages.append(extract_page_record_from_markdown(body_text or "", url=target_url))
            continue

        rec, links = extract_page_record_from_html(body_text or "", url=target_url)
        pages.append(rec)

        # Insert high-value discovered same-origin links ahead of remaining seed guesses
        discovered = _same_origin_priority_links(target_url, links)
        insert_pos = idx
        for link_url in discovered:
            if link_url not in seen_frontier:
                seen_frontier.add(link_url)
                frontier.insert(insert_pos, link_url)
                insert_pos += 1

    roles_discovered = sorted({str(p.get("page_role") or "other") for p in pages})
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "web_crawl",
        "ok": len(pages) > 0,
        "site_url": norm_site_url,
        "blocked": blocked,
        "blocked_reason": blocked_reason,
        "fallback_hint": FALLBACK_HINT if (blocked or not pages) else "",
        "pages": pages,
        "page_count": len(pages),
        "roles_discovered": roles_discovered,
        "attempted_urls": attempted_urls,
        "errors": errors,
        "crawled_at_utc": _utc_now_iso(),
        "zero_gcp": True,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="site_evidence_crawler.py",
        description="403-resilient site evidence crawler & offline local file drop ingestor.",
    )
    parser.add_argument(
        "--local-files",
        nargs="+",
        default=None,
        help="One or more local HTML/Markdown/TXT/JSON files or directories to ingest offline.",
    )
    parser.add_argument(
        "--site-url",
        default="",
        help="Target site URL (used as crawl target, or base URL for --local-files).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help=f"Maximum pages to crawl (default: {DEFAULT_MAX_PAGES}, max: {MAX_ALLOWED_PAGES}).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"Per-request timeout in seconds (default: {DEFAULT_TIMEOUT_SECONDS}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit strict RFC-8259 JSON output.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.local_files:
        result = ingest_local_site_files(args.local_files, site_url=args.site_url)
    elif args.site_url:
        result = crawl_site_pages(
            args.site_url,
            max_pages=args.max_pages,
            timeout_seconds=args.timeout,
        )
    else:
        print("error: provide --local-files <path...> or --site-url <url>", file=sys.stderr)
        return 2

    if args.json_output:
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(
            f"site_evidence_crawler: mode={result['mode']} ok={result['ok']} "
            f"pages={result['page_count']} roles={','.join(result['roles_discovered']) or 'none'}"
        )
        if result.get("blocked"):
            print(f"blocked: {result.get('blocked_reason')}")
            print(f"hint: {result.get('fallback_hint')}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
