#!/usr/bin/env python3
"""Standalone Offline Local Site Audit CLI (TASK-257).

Audits one or more local HTML files (`--html-file`, repeatable) and/or a target
URL (`--url`, strictly validated offline with zero HTTP requests) for core
technical SEO / GEO hygiene:

  - Title tag presence, uniqueness, and length bounds
  - Meta description presence, uniqueness, and length bounds
  - Canonical link presence, strict URL/port validation, HTTPS, and alignment
  - H1-H6 heading hierarchy (H1 presence/uniqueness, skipped levels, empty tags)
  - Visible word count (excluding script/style/noscript/template blocks)
  - Internal vs external link hygiene (malformed URLs/ports, javascript:, empty
    hrefs/anchor text, target="_blank" without rel="noopener")
  - JSON-LD structured data presence, strict RFC-8259 parsing, and @type extraction
  - Image alt-attribute coverage

Writes into `--output-dir` (when provided):
  1. `site_audit.json` — strict RFC-8259 JSON (`allow_nan=False`), UTC ISO-8601
     timestamp (`datetime.now(timezone.utc)`), `zero_gcp: true`, `zero_network: true`,
     directly consumable by `scripts/local_export_bundle.py --audit`.
  2. `SITE_AUDIT_REPORT.md` — human-readable score, metrics, and issue breakdown
     with zero machine-specific `file:///` links.

Strictly stdlib-only, zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
from typing import Any, Sequence
from urllib.parse import urlparse

SCHEMA_VERSION = "local_site_audit_v1"
AUDIT_JSON_FILENAME = "site_audit.json"
AUDIT_REPORT_FILENAME = "SITE_AUDIT_REPORT.md"

_TITLE_MIN_CHARS = 30
_TITLE_MAX_CHARS = 60
_META_DESC_MIN_CHARS = 120
_META_DESC_MAX_CHARS = 160
_THIN_CONTENT_WORDS = 300
_URL_MAX_LENGTH = 115
_URL_MAX_DEPTH = 5

_WORD_RE = re.compile(r"\b\w+(?:['’-]\w+)*\b", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")
_ALLOWED_HTTP_SCHEMES = frozenset({"http", "https"})
_IGNORED_TEXT_TAGS = frozenset({"script", "style", "noscript", "template"})
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})


class AuditInputError(ValueError):
    """Raised when CLI input paths, URLs, or arguments fail validation."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _has_traversal_segment(raw_path: str) -> bool:
    posix_parts = PurePosixPath(raw_path.replace("\\", "/")).parts
    win_parts = PureWindowsPath(raw_path).parts
    return any(part == ".." for part in posix_parts) or any(part == ".." for part in win_parts)


def validate_path_arg(raw: str | Path, label: str, *, must_exist_file: bool = False) -> Path:
    """Validate a local filesystem path against null bytes, control chars, and traversal."""
    if isinstance(raw, Path):
        raw_str = str(raw)
    elif isinstance(raw, str):
        raw_str = raw
    else:
        raise AuditInputError(f"{label} must be a path string.")

    if not raw_str or not raw_str.strip():
        raise AuditInputError(f"{label} must not be empty.")
    if "\x00" in raw_str or _has_control_or_null(raw_str):
        raise AuditInputError(f"{label} contains forbidden null or control characters.")
    if _has_traversal_segment(raw_str):
        raise AuditInputError(f"{label} contains forbidden path traversal segment ('..').")

    try:
        resolved = Path(raw_str).expanduser().resolve()
    except (OSError, ValueError) as exc:
        raise AuditInputError(f"Invalid {label}: {exc}") from exc

    if must_exist_file:
        if not resolved.exists():
            raise AuditInputError(f"{label} does not exist: {resolved.name}")
        if not resolved.is_file():
            raise AuditInputError(f"{label} must be a regular file, not a directory: {resolved.name}")
    return resolved


def parse_and_validate_url(
    raw_url: str,
    *,
    require_http_scheme: bool = True,
    allow_relative: bool = False,
) -> dict[str, Any]:
    """Strictly validate a URL offline using guarded `urlparse` + `.port`."""
    if not isinstance(raw_url, str):
        raise AuditInputError("URL must be a string.")
    cleaned = raw_url.strip()
    if not cleaned:
        raise AuditInputError("URL must not be empty.")
    if "\x00" in cleaned or _has_control_or_null(cleaned):
        raise AuditInputError("URL contains forbidden null or control characters.")

    try:
        parsed = urlparse(cleaned)
        port = parsed.port
    except ValueError as exc:
        raise AuditInputError(f"Malformed URL {cleaned!r}: {exc}") from exc

    scheme = (parsed.scheme or "").lower()
    hostname = (parsed.hostname or "").lower()

    if not scheme and allow_relative:
        if parsed.netloc and not hostname:
            raise AuditInputError(f"Malformed URL host in {cleaned!r}.")
        return {
            "raw": cleaned,
            "scheme": "",
            "hostname": hostname,
            "port": port,
            "path": parsed.path or "",
            "query": parsed.query or "",
            "fragment": parsed.fragment or "",
            "is_relative": True,
        }

    if require_http_scheme:
        if scheme not in _ALLOWED_HTTP_SCHEMES:
            raise AuditInputError(
                f"Unsupported URL scheme {scheme!r}; expected 'http' or 'https'."
            )
        if not hostname:
            raise AuditInputError(f"URL is missing a valid hostname: {cleaned!r}")
        if any(ch.isspace() for ch in hostname):
            raise AuditInputError(f"URL hostname contains whitespace: {cleaned!r}")

    return {
        "raw": cleaned,
        "scheme": scheme,
        "hostname": hostname,
        "port": port,
        "path": parsed.path or "/",
        "query": parsed.query or "",
        "fragment": parsed.fragment or "",
        "is_relative": False,
    }


def _normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text).strip()


def _extract_json_ld_types(obj: Any, out: list[str]) -> None:
    if isinstance(obj, dict):
        t = obj.get("@type")
        if isinstance(t, str) and t.strip():
            out.append(t.strip())
        elif isinstance(t, list):
            for item in t:
                if isinstance(item, str) and item.strip():
                    out.append(item.strip())
        graph = obj.get("@graph")
        if isinstance(graph, list):
            for node in graph:
                _extract_json_ld_types(node, out)
    elif isinstance(obj, list):
        for item in obj:
            _extract_json_ld_types(item, out)


class _OfflineHTMLAuditParser(HTMLParser):
    """Stdlib HTML parser collecting SEO/GEO audit signals without any network I/O."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.titles: list[str] = []
        self.meta_descriptions: list[str] = []
        self.canonicals: list[str] = []
        self.headings: list[tuple[int, str]] = []
        self.links: list[dict[str, str]] = []
        self.images: list[dict[str, Any]] = []
        self.json_ld_blocks: list[str] = []
        self.visible_text_chunks: list[str] = []

        self._in_title = False
        self._title_buf: list[str] = []
        self._ignored_depth = 0
        self._in_json_ld = False
        self._json_ld_buf: list[str] = []
        self._heading_stack: list[tuple[int, list[str]]] = []
        self._anchor_stack: list[tuple[dict[str, str], list[str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map: dict[str, str | None] = {}
        for k, v in attrs:
            if k is not None:
                attr_map[k.lower()] = v

        if tag_l == "title":
            self._in_title = True
            self._title_buf = []
        elif tag_l == "meta":
            name = (attr_map.get("name") or "").strip().lower()
            if name == "description":
                content = attr_map.get("content")
                self.meta_descriptions.append(_normalize_text(content or ""))
        elif tag_l == "link":
            rel_tokens = {
                tok.strip().lower()
                for tok in (attr_map.get("rel") or "").split()
                if tok.strip()
            }
            if "canonical" in rel_tokens:
                self.canonicals.append((attr_map.get("href") or "").strip())
        elif tag_l in _HEADING_TAGS:
            level = int(tag_l[1])
            self._heading_stack.append((level, []))
        elif tag_l == "a":
            info = {
                "href": (attr_map.get("href") or "").strip() if "href" in attr_map else "",
                "has_href": "1" if "href" in attr_map else "0",
                "target": (attr_map.get("target") or "").strip().lower(),
                "rel": (attr_map.get("rel") or "").strip().lower(),
                "aria_label": _normalize_text(attr_map.get("aria-label") or ""),
            }
            self._anchor_stack.append((info, []))
        elif tag_l == "img":
            has_alt = "alt" in attr_map and attr_map.get("alt") is not None
            alt_text = _normalize_text(attr_map.get("alt") or "") if has_alt else ""
            self.images.append(
                {
                    "src": (attr_map.get("src") or "").strip(),
                    "has_alt": has_alt,
                    "alt": alt_text,
                }
            )
            if self._anchor_stack and alt_text:
                self._anchor_stack[-1][1].append(alt_text)

        if tag_l in _IGNORED_TEXT_TAGS:
            self._ignored_depth += 1
            if tag_l == "script":
                script_type = (attr_map.get("type") or "").split(";", 1)[0].strip().lower()
                if script_type == "application/ld+json":
                    self._in_json_ld = True
                    self._json_ld_buf = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        tag_l = tag.lower()
        if tag_l in _IGNORED_TEXT_TAGS or tag_l in _HEADING_TAGS or tag_l in ("title", "a"):
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "title" and self._in_title:
            self.titles.append(_normalize_text("".join(self._title_buf)))
            self._in_title = False
            self._title_buf = []
        elif tag_l in _HEADING_TAGS and self._heading_stack:
            level = int(tag_l[1])
            for idx in range(len(self._heading_stack) - 1, -1, -1):
                if self._heading_stack[idx][0] == level:
                    h_level, buf = self._heading_stack.pop(idx)
                    self.headings.append((h_level, _normalize_text("".join(buf))))
                    break
        elif tag_l == "a" and self._anchor_stack:
            info, buf = self._anchor_stack.pop()
            anchor_text = _normalize_text(" ".join(buf)) or info.get("aria_label", "")
            self.links.append(
                {
                    "href": info["href"],
                    "has_href": info["has_href"],
                    "target": info["target"],
                    "rel": info["rel"],
                    "text": anchor_text,
                }
            )

        if tag_l in _IGNORED_TEXT_TAGS:
            if tag_l == "script" and self._in_json_ld:
                self.json_ld_blocks.append("".join(self._json_ld_buf).strip())
                self._in_json_ld = False
                self._json_ld_buf = []
            if self._ignored_depth > 0:
                self._ignored_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_buf.append(data)
        if self._in_title:
            self._title_buf.append(data)
        if self._ignored_depth == 0:
            if data.strip():
                self.visible_text_chunks.append(data)
            if self._heading_stack:
                self._heading_stack[-1][1].append(data)
            if self._anchor_stack:
                self._anchor_stack[-1][1].append(data)


def _grade_for_score(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 60:
        return "D"
    return "F"


def audit_target_url_offline(url_info: dict[str, Any]) -> dict[str, Any]:
    """Perform strictly offline URL hygiene checks (zero network calls)."""
    issues: list[dict[str, Any]] = []
    score = 100

    raw = url_info["raw"]
    scheme = url_info["scheme"]
    path = url_info["path"]

    if scheme != "https":
        score -= 15
        issues.append(
            {
                "severity": "warning",
                "code": "url_not_https",
                "message": f"Target URL uses insecure scheme '{scheme}'; prefer 'https'.",
            }
        )
    if len(raw) > _URL_MAX_LENGTH:
        score -= 5
        issues.append(
            {
                "severity": "info",
                "code": "url_too_long",
                "message": f"Target URL length ({len(raw)} chars) exceeds {_URL_MAX_LENGTH} chars.",
            }
        )
    if any(ch.isupper() for ch in path):
        score -= 5
        issues.append(
            {
                "severity": "warning",
                "code": "url_uppercase_path",
                "message": "Target URL path contains uppercase characters; prefer lowercase slugs.",
            }
        )
    if "_" in path:
        score -= 3
        issues.append(
            {
                "severity": "info",
                "code": "url_underscores_in_path",
                "message": "Target URL path contains underscores; prefer hyphens for SEO slugs.",
            }
        )
    if "//" in path:
        score -= 5
        issues.append(
            {
                "severity": "warning",
                "code": "url_double_slash_path",
                "message": "Target URL path contains consecutive slashes ('//').",
            }
        )
    segments = [seg for seg in path.split("/") if seg]
    if len(segments) > _URL_MAX_DEPTH:
        score -= 4
        issues.append(
            {
                "severity": "info",
                "code": "url_deep_path",
                "message": f"Target URL path depth ({len(segments)}) exceeds {_URL_MAX_DEPTH} segments.",
            }
        )

    score = max(0, min(100, score))
    return {
        "url": raw,
        "scheme": scheme,
        "hostname": url_info["hostname"],
        "port": url_info["port"],
        "path": path,
        "path_depth": len(segments),
        "length": len(raw),
        "score": score,
        "grade": _grade_for_score(score),
        "issues": issues,
    }


def audit_html_content(
    html_text: str,
    *,
    source_name: str,
    target_url_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit an HTML document offline and return structured metrics, issues, and score."""
    parser = _OfflineHTMLAuditParser()
    parser.feed(html_text)
    parser.close()

    issues: list[dict[str, Any]] = []
    score = 100

    def _add_issue(severity: str, code: str, message: str, penalty: int) -> None:
        nonlocal score
        score -= penalty
        issues.append({"severity": severity, "code": code, "message": message})

    # 1. Title analysis
    non_empty_titles = [t for t in parser.titles if t]
    title_text = non_empty_titles[0] if non_empty_titles else ""
    title_len = len(title_text)
    if not title_text:
        _add_issue("critical", "missing_title", "Page is missing a non-empty <title> tag.", 15)
    else:
        if len(parser.titles) > 1:
            _add_issue(
                "warning",
                "duplicate_title",
                f"Found {len(parser.titles)} <title> tags; keep exactly 1.",
                5,
            )
        if title_len < _TITLE_MIN_CHARS:
            _add_issue(
                "warning",
                "title_too_short",
                f"Title length ({title_len} chars) is below recommended {_TITLE_MIN_CHARS} chars.",
                5,
            )
        elif title_len > _TITLE_MAX_CHARS:
            _add_issue(
                "warning",
                "title_too_long",
                f"Title length ({title_len} chars) exceeds recommended {_TITLE_MAX_CHARS} chars.",
                5,
            )

    # 2. Meta description analysis
    non_empty_descs = [d for d in parser.meta_descriptions if d]
    desc_text = non_empty_descs[0] if non_empty_descs else ""
    desc_len = len(desc_text)
    if not desc_text:
        _add_issue(
            "warning",
            "missing_meta_description",
            "Page is missing a non-empty <meta name=\"description\"> tag.",
            10,
        )
    else:
        if len(parser.meta_descriptions) > 1:
            _add_issue(
                "warning",
                "duplicate_meta_description",
                f"Found {len(parser.meta_descriptions)} meta description tags; keep exactly 1.",
                3,
            )
        if desc_len < _META_DESC_MIN_CHARS:
            _add_issue(
                "warning",
                "meta_description_too_short",
                f"Meta description length ({desc_len} chars) is below {_META_DESC_MIN_CHARS} chars.",
                4,
            )
        elif desc_len > _META_DESC_MAX_CHARS:
            _add_issue(
                "warning",
                "meta_description_too_long",
                f"Meta description length ({desc_len} chars) exceeds {_META_DESC_MAX_CHARS} chars.",
                4,
            )

    # 3. Canonical analysis (strictly guarded urlparse + .port)
    canonical_href = parser.canonicals[0] if parser.canonicals else ""
    canonical_valid = False
    canonical_host = ""
    if not parser.canonicals:
        _add_issue("warning", "missing_canonical", "Page is missing a <link rel=\"canonical\"> tag.", 8)
    else:
        if len(parser.canonicals) > 1:
            _add_issue(
                "critical",
                "multiple_canonicals",
                f"Found {len(parser.canonicals)} canonical link tags; specify exactly 1.",
                10,
            )
        try:
            canon_info = parse_and_validate_url(canonical_href, require_http_scheme=True)
            canonical_valid = True
            canonical_host = canon_info["hostname"]
            if canon_info["scheme"] != "https":
                _add_issue(
                    "warning",
                    "non_https_canonical",
                    f"Canonical URL uses '{canon_info['scheme']}' instead of 'https'.",
                    4,
                )
            if target_url_info is not None:
                if (
                    canon_info["hostname"] != target_url_info["hostname"]
                    or canon_info["path"].rstrip("/") != target_url_info["path"].rstrip("/")
                ):
                    _add_issue(
                        "info",
                        "canonical_differs_from_target_url",
                        "Canonical URL differs from the provided --url target.",
                        3,
                    )
        except AuditInputError as exc:
            _add_issue("critical", "malformed_canonical", f"Invalid canonical URL: {exc}", 12)

    # 4. H1-H6 heading hierarchy
    heading_counts = {f"h{i}": 0 for i in range(1, 7)}
    h1_texts: list[str] = []
    empty_headings = 0
    skipped_transitions: list[str] = []
    prev_level: int | None = None

    for level, text in parser.headings:
        heading_counts[f"h{level}"] += 1
        if level == 1 and text:
            h1_texts.append(text)
        if not text:
            empty_headings += 1
        if prev_level is not None and level > prev_level + 1:
            skipped_transitions.append(f"h{prev_level}->h{level}")
        prev_level = level

    if heading_counts["h1"] == 0:
        _add_issue("critical", "missing_h1", "Page is missing an <h1> heading.", 15)
    elif heading_counts["h1"] > 1:
        _add_issue(
            "warning",
            "multiple_h1",
            f"Found {heading_counts['h1']} <h1> headings; prefer a single primary <h1>.",
            6,
        )
    if skipped_transitions:
        _add_issue(
            "warning",
            "heading_level_skipped",
            f"Heading hierarchy skips levels: {', '.join(skipped_transitions[:5])}.",
            4,
        )
    if empty_headings > 0:
        _add_issue(
            "warning",
            "empty_heading",
            f"Found {empty_headings} empty heading tag(s).",
            3,
        )

    # 5. Visible word count
    visible_text = " ".join(parser.visible_text_chunks)
    words = _WORD_RE.findall(visible_text)
    word_count = len(words)
    if word_count == 0:
        _add_issue("critical", "empty_body_content", "Page has 0 visible words.", 15)
    elif word_count < _THIN_CONTENT_WORDS:
        _add_issue(
            "warning",
            "thin_content",
            f"Visible word count ({word_count}) is below recommended {_THIN_CONTENT_WORDS} words.",
            10,
        )

    # 6. Internal vs external link hygiene (strictly guarded urlparse + .port)
    base_host = (target_url_info["hostname"] if target_url_info else "") or canonical_host
    internal_links = 0
    external_links = 0
    anchor_links = 0
    special_links = 0
    empty_href_links = 0
    javascript_links = 0
    malformed_links = 0
    empty_anchor_text_links = 0
    unsafe_target_blank_links = 0
    malformed_link_samples: list[str] = []

    for link in parser.links:
        href = link["href"]
        text = link["text"]
        target = link["target"]
        rel_tokens = set(link["rel"].split())

        if not text:
            empty_anchor_text_links += 1

        if not href:
            empty_href_links += 1
            continue
        if href.startswith("#"):
            anchor_links += 1
            continue

        lower_href = href.lower()
        if lower_href.startswith("javascript:"):
            javascript_links += 1
            continue
        if lower_href.startswith(("mailto:", "tel:", "sms:")):
            special_links += 1
            continue

        if _has_control_or_null(href):
            malformed_links += 1
            if len(malformed_link_samples) < 5:
                malformed_link_samples.append(repr(href[:80]))
            continue

        try:
            parsed_link = urlparse(href)
            _ = parsed_link.port
        except ValueError:
            malformed_links += 1
            if len(malformed_link_samples) < 5:
                malformed_link_samples.append(href[:80])
            continue

        scheme = (parsed_link.scheme or "").lower()
        host = (parsed_link.hostname or "").lower()

        if not scheme and not parsed_link.netloc:
            internal_links += 1
        elif scheme in _ALLOWED_HTTP_SCHEMES or (not scheme and parsed_link.netloc):
            if not host:
                malformed_links += 1
                if len(malformed_link_samples) < 5:
                    malformed_link_samples.append(href[:80])
                continue
            if base_host and host == base_host:
                internal_links += 1
            else:
                external_links += 1
                if target == "_blank" and "noopener" not in rel_tokens:
                    unsafe_target_blank_links += 1
        else:
            malformed_links += 1
            if len(malformed_link_samples) < 5:
                malformed_link_samples.append(href[:80])

    if malformed_links > 0:
        _add_issue(
            "warning",
            "malformed_links",
            f"Found {malformed_links} malformed link href(s).",
            6,
        )
    if javascript_links > 0:
        _add_issue(
            "warning",
            "javascript_links",
            f"Found {javascript_links} 'javascript:' link(s); use real URLs or <button>.",
            4,
        )
    if empty_href_links > 0:
        _add_issue(
            "warning",
            "empty_href_links",
            f"Found {empty_href_links} <a> tag(s) with missing/empty href.",
            3,
        )
    if unsafe_target_blank_links > 0:
        _add_issue(
            "warning",
            "unsafe_target_blank_links",
            f"Found {unsafe_target_blank_links} external target=\"_blank\" link(s) missing rel=\"noopener\".",
            4,
        )
    if empty_anchor_text_links > 0:
        _add_issue(
            "info",
            "empty_anchor_text_links",
            f"Found {empty_anchor_text_links} link(s) without visible anchor text or aria-label.",
            2,
        )

    # 7. JSON-LD schema presence & strict RFC-8259 validation
    valid_json_ld = 0
    invalid_json_ld = 0
    json_ld_types: list[str] = []
    json_ld_errors: list[str] = []

    for idx, block in enumerate(parser.json_ld_blocks, start=1):
        if not block:
            invalid_json_ld += 1
            json_ld_errors.append(f"block #{idx}: empty JSON-LD script")
            continue
        try:
            parsed_ld = json.loads(block, parse_constant=_reject_non_finite_constant)
            if not isinstance(parsed_ld, (dict, list)):
                raise ValueError(f"Expected JSON object/array, got {type(parsed_ld).__name__}")
            valid_json_ld += 1
            _extract_json_ld_types(parsed_ld, json_ld_types)
        except (json.JSONDecodeError, ValueError, RecursionError) as exc:
            invalid_json_ld += 1
            json_ld_errors.append(f"block #{idx}: {exc}")

    if not parser.json_ld_blocks:
        _add_issue(
            "warning",
            "missing_json_ld",
            "Page has no <script type=\"application/ld+json\"> structured data.",
            8,
        )
    elif invalid_json_ld > 0:
        _add_issue(
            "critical",
            "invalid_json_ld",
            f"Found {invalid_json_ld} invalid JSON-LD block(s).",
            12,
        )

    # 8. Image alt coverage
    total_images = len(parser.images)
    images_with_alt = sum(1 for img in parser.images if img["has_alt"] and bool(img["alt"]))
    images_empty_alt = sum(1 for img in parser.images if img["has_alt"] and not img["alt"])
    images_missing_alt = sum(1 for img in parser.images if not img["has_alt"])
    alt_coverage_pct = (
        100.0 if total_images == 0 else round((images_with_alt / total_images) * 100.0, 2)
    )

    if images_missing_alt > 0:
        _add_issue(
            "warning",
            "images_missing_alt",
            f"{images_missing_alt} of {total_images} <img> tag(s) are missing an alt attribute.",
            8,
        )
    if images_empty_alt > 0:
        _add_issue(
            "info",
            "images_empty_alt",
            f"{images_empty_alt} of {total_images} <img> tag(s) have empty alt=\"\" (ensure decorative only).",
            2,
        )

    score = max(0, min(100, score))
    sha256_hex = hashlib.sha256(html_text.encode("utf-8")).hexdigest()

    return {
        "source": source_name,
        "sha256": sha256_hex,
        "score": score,
        "grade": _grade_for_score(score),
        "title": {
            "text": title_text,
            "length": title_len,
            "count": len(parser.titles),
        },
        "meta_description": {
            "text": desc_text,
            "length": desc_len,
            "count": len(parser.meta_descriptions),
        },
        "canonical": {
            "href": canonical_href,
            "count": len(parser.canonicals),
            "valid": canonical_valid,
        },
        "headings": {
            "counts": heading_counts,
            "total": len(parser.headings),
            "h1_texts": h1_texts,
            "skipped_transitions": skipped_transitions,
            "empty_count": empty_headings,
        },
        "word_count": word_count,
        "links": {
            "total": len(parser.links),
            "base_host": base_host,
            "internal": internal_links,
            "external": external_links,
            "anchor": anchor_links,
            "special": special_links,
            "empty_href": empty_href_links,
            "javascript": javascript_links,
            "malformed": malformed_links,
            "empty_anchor_text": empty_anchor_text_links,
            "unsafe_target_blank": unsafe_target_blank_links,
            "malformed_samples": malformed_link_samples,
        },
        "json_ld": {
            "total_blocks": len(parser.json_ld_blocks),
            "valid_blocks": valid_json_ld,
            "invalid_blocks": invalid_json_ld,
            "types": sorted(set(json_ld_types)),
            "errors": json_ld_errors,
        },
        "images": {
            "total": total_images,
            "with_alt": images_with_alt,
            "empty_alt": images_empty_alt,
            "missing_alt": images_missing_alt,
            "alt_coverage_pct": alt_coverage_pct,
        },
        "issues": issues,
    }


def render_markdown_report(audit_payload: dict[str, Any]) -> str:
    """Render a portable Markdown report (zero machine-specific `file:///` links)."""
    summary = audit_payload["summary"]
    lines: list[str] = [
        "# Offline Local Site Audit Report",
        "",
        f"- **Generated (UTC):** `{audit_payload['generated_at']}`",
        f"- **Schema:** `{audit_payload['schema_version']}`",
        f"- **Zero GCP / Zero Network:** `true` / `true`",
        f"- **Overall Score:** **{summary['overall_score']}/100 (Grade {summary['overall_grade']})**",
        f"- **Pages Audited:** `{summary['pages_audited']}`",
        f"- **Issues:** `{summary['total_issues']}` "
        f"(Critical: `{summary['critical_count']}`, Warning: `{summary['warning_count']}`, Info: `{summary['info_count']}`)",
        "",
    ]

    url_audit = audit_payload.get("target_url_audit")
    if isinstance(url_audit, dict):
        lines.extend(
            [
                "## Target URL Audit (Offline)",
                "",
                f"- **URL:** `{url_audit['url']}`",
                f"- **Scheme / Host / Path Depth:** `{url_audit['scheme']}` / `{url_audit['hostname']}` / `{url_audit['path_depth']}`",
                f"- **URL Score:** **{url_audit['score']}/100 (Grade {url_audit['grade']})**",
                "",
            ]
        )
        if url_audit["issues"]:
            lines.append("| Severity | Code | Message |")
            lines.append("| --- | --- | --- |")
            for iss in url_audit["issues"]:
                lines.append(f"| `{iss['severity']}` | `{iss['code']}` | {iss['message']} |")
            lines.append("")

    pages = audit_payload.get("pages") or []
    if pages:
        lines.extend(
            [
                "## Audited HTML Pages",
                "",
                "| Source | Score | Grade | Words | H1s | Links (Int/Ext/Bad) | JSON-LD Types | Img Alt % | Issues |",
                "| --- | ---: | :---: | ---: | ---: | --- | --- | ---: | ---: |",
            ]
        )
        for p in pages:
            ld_types = ", ".join(p["json_ld"]["types"]) or "none"
            links_str = f"{p['links']['internal']}/{p['links']['external']}/{p['links']['malformed']}"
            lines.append(
                f"| `{p['source']}` | {p['score']} | {p['grade']} | {p['word_count']} | "
                f"{p['headings']['counts']['h1']} | {links_str} | {ld_types} | "
                f"{p['images']['alt_coverage_pct']:.1f}% | {len(p['issues'])} |"
            )
        lines.append("")

        lines.append("## Issue Breakdown")
        lines.append("")
        for p in pages:
            lines.append(f"### `{p['source']}` ({p['score']}/100, Grade {p['grade']})")
            lines.append("")
            if not p["issues"]:
                lines.append("_No issues detected._")
                lines.append("")
                continue
            lines.append("| Severity | Code | Message |")
            lines.append("| --- | --- | --- |")
            for iss in p["issues"]:
                lines.append(f"| `{iss['severity']}` | `{iss['code']}` | {iss['message']} |")
            lines.append("")

    lines.extend(
        [
            "## Artifacts",
            "",
            f"- Machine-readable audit JSON: `{AUDIT_JSON_FILENAME}`",
            f"- Markdown audit report: `{AUDIT_REPORT_FILENAME}`",
            "",
        ]
    )
    return "\n".join(lines)


def run_offline_site_audit(
    *,
    html_files: Sequence[str | Path] = (),
    target_url: str | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute the full offline site audit and optionally write JSON + Markdown reports."""
    if not html_files and not (target_url and target_url.strip()):
        raise AuditInputError("Provide at least one --html-file or a --url to audit.")

    validated_files: list[Path] = [
        validate_path_arg(p, f"--html-file[{idx}]", must_exist_file=True)
        for idx, p in enumerate(html_files)
    ]

    target_url_info: dict[str, Any] | None = None
    target_url_audit: dict[str, Any] | None = None
    if target_url is not None and target_url.strip():
        target_url_info = parse_and_validate_url(target_url, require_http_scheme=True)
        target_url_audit = audit_target_url_offline(target_url_info)

    validated_out_dir: Path | None = None
    if output_dir is not None:
        validated_out_dir = validate_path_arg(output_dir, "--output-dir", must_exist_file=False)

    pages: list[dict[str, Any]] = []
    for file_path in validated_files:
        try:
            html_text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise AuditInputError(f"Failed to read HTML file {file_path.name}: {exc}") from exc
        pages.append(
            audit_html_content(
                html_text,
                source_name=file_path.name,
                target_url_info=target_url_info,
            )
        )

    all_issues: list[dict[str, Any]] = []
    for p in pages:
        all_issues.extend(p["issues"])
    if target_url_audit is not None:
        all_issues.extend(target_url_audit["issues"])

    if pages:
        overall_score = round(sum(p["score"] for p in pages) / len(pages))
    elif target_url_audit is not None:
        overall_score = target_url_audit["score"]
    else:
        overall_score = 0

    critical_count = sum(1 for i in all_issues if i["severity"] == "critical")
    warning_count = sum(1 for i in all_issues if i["severity"] == "warning")
    info_count = sum(1 for i in all_issues if i["severity"] == "info")

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "target_url": target_url_info["raw"] if target_url_info else None,
        "target_url_audit": target_url_audit,
        "summary": {
            "pages_audited": len(pages),
            "overall_score": overall_score,
            "overall_grade": _grade_for_score(overall_score),
            "total_issues": len(all_issues),
            "critical_count": critical_count,
            "warning_count": warning_count,
            "info_count": info_count,
        },
        "pages": pages,
        "outputs": {
            "output_dir": str(validated_out_dir) if validated_out_dir else None,
            "audit_json": None,
            "audit_report_md": None,
        },
    }

    if validated_out_dir is not None:
        validated_out_dir.mkdir(parents=True, exist_ok=True)
        audit_json_path = validated_out_dir / AUDIT_JSON_FILENAME
        report_md_path = validated_out_dir / AUDIT_REPORT_FILENAME
        payload["outputs"]["audit_json"] = AUDIT_JSON_FILENAME
        payload["outputs"]["audit_report_md"] = AUDIT_REPORT_FILENAME

        serialized_json = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        audit_json_path.write_text(serialized_json, encoding="utf-8")
        report_md_path.write_text(render_markdown_report(payload), encoding="utf-8")

    return payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Offline local SEO/GEO site audit CLI (zero GCP, zero network). "
            "Audits local HTML files and/or target URLs and writes site_audit.json + SITE_AUDIT_REPORT.md."
        )
    )
    parser.add_argument(
        "--html-file",
        action="append",
        default=[],
        help="Path to a local HTML file to audit (repeatable).",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Optional target URL to validate offline and use as base host (no HTTP requests made).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional output directory to write site_audit.json and SITE_AUDIT_REPORT.md.",
    )
    parser.add_argument(
        "--min-score",
        type=int,
        default=0,
        help="Optional minimum overall score threshold (0-100); exits 1 if below threshold.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit strict RFC-8259 JSON summary to stdout.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.min_score < 0 or args.min_score > 100:
        err = {"status": "error", "error": "--min-score must be between 0 and 100."}
        if args.json:
            print(json.dumps(err, allow_nan=False))
        else:
            print(f"ERROR: {err['error']}", file=sys.stderr)
        return 2

    try:
        result = run_offline_site_audit(
            html_files=args.html_file,
            target_url=args.url,
            output_dir=args.output_dir,
        )
    except AuditInputError as exc:
        err = {"status": "error", "error": str(exc)}
        if args.json:
            print(json.dumps(err, allow_nan=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    overall_score = int(result["summary"]["overall_score"])
    passed_threshold = overall_score >= args.min_score
    output_obj = {"status": "ok" if passed_threshold else "below_threshold", **result}

    if args.json:
        print(json.dumps(output_obj, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        s = result["summary"]
        print(
            f"Offline Site Audit: {s['overall_score']}/100 (Grade {s['overall_grade']}) | "
            f"pages={s['pages_audited']} | issues={s['total_issues']} "
            f"(critical={s['critical_count']}, warning={s['warning_count']}, info={s['info_count']})"
        )
        if args.output_dir:
            print(f"Wrote {AUDIT_JSON_FILENAME} and {AUDIT_REPORT_FILENAME} to {result['outputs']['output_dir']}")

    return 0 if passed_threshold else 1


if __name__ == "__main__":
    raise SystemExit(main())
