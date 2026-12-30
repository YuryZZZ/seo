"""Fetch one public page and measure it. Respects robots.txt, identifies itself,
and never guesses: a page that cannot be fetched is recorded with its status."""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from typing import Any, Callable

USER_AGENT = "search-silo-audit/0.1 (+site owner SEO research)"
SKIP = {"script", "style", "noscript", "template", "svg"}
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’\-]*")
FACT_NUM = re.compile(r"(?:£|\$|€)\d[\d,.]*|\b\d+(?:\.\d+)?%|\b(?:19|20)\d{2}\b|\b\d[\d,.]*\s*(?:days?|weeks?|months?|years?|ms|px|gb|mb|m2|sqm)\b", re.I)
# Google deprecated rich-result schema types (2025-2026)
DEPRECATED_SCHEMA_TYPES = {
    "ClaimReview", "CourseInfo", "EstimatedSalary", "FAQPage", "HowTo", "LearningVideo",
    "PracticeProblem", "PracticeProblems", "SpecialAnnouncement", "VehicleListing",
}
ENTITY_ANCHOR_TYPES = {"Organization", "LocalBusiness", "OnlineStore", "Person", "ProfilePage", "WebSite"}
ROBOTS_TTL_S = 3600
_robots: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None, bool]] = {}
X_ROBOTS: dict[str, str] = {}          # final URL -> X-Robots-Tag header seen on the last fetch


class UnsafeUrl(ValueError):
    """The URL is not a public http(s) address."""


def _resolve(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


RESOLVE: Callable[[str, int], list[str]] = _resolve


def validate_public_url(url: str) -> None:
    """Allow only http/https URLs whose host resolves to public addresses. Pages and
    sitemaps come from third-party sites, so they must never steer a request at
    localhost, a private network or a cloud metadata address."""
    if not isinstance(url, str):
        raise UnsafeUrl("only public http(s) URLs are fetched: <non-string>")
    try:
        parts = urllib.parse.urlparse(url)
        port = parts.port
    except ValueError as exc:
        raise UnsafeUrl(f"invalid URL: {url[:120]}") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeUrl(f"only public http(s) URLs are fetched: {url[:120]}")
    try:
        addresses = RESOLVE(parts.hostname, port or (443 if parts.scheme == "https" else 80))
    except OSError as exc:
        raise UnsafeUrl(f"cannot resolve host {parts.hostname}: {exc}") from exc
    for addr in addresses:
        try:
            ip = ipaddress.ip_address(str(addr).split("%")[0])
        except ValueError as exc:
            raise UnsafeUrl(f"host {parts.hostname} resolved to an invalid address") from exc
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified or not ip.is_global):
            raise UnsafeUrl(f"host {parts.hostname} resolves to a non-public address")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_url(newurl)             # every hop is re-checked
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_CheckedRedirect)


def domain_of(url: str) -> str:
    if not isinstance(url, str):
        return ""
    raw = url.strip()
    if not raw:
        return ""
    try:
        host = urllib.parse.urlparse(raw if "//" in raw else "//" + raw).netloc.lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _default_fetch(url: str, timeout: float = 20.0) -> tuple[int, str, str]:
    validate_public_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read(3_000_000)
            charset = resp.headers.get_content_charset() or "utf-8"
            final = resp.geturl()
            X_ROBOTS[final] = resp.headers.get("X-Robots-Tag", "") or ""
            return resp.status, raw.decode(charset, "replace"), final
    except urllib.error.HTTPError as exc:
        return exc.code, "", url


FETCH: Callable[[str], tuple[int, str, str]] = _default_fetch


def allowed_by_robots(url: str) -> bool:
    """robots.txt check. No file (4xx) means allowed. A server error or an unreachable
    robots.txt means NOT allowed (RFC 9309), so a struggling site is left alone."""
    if not isinstance(url, str):
        raise UnsafeUrl("invalid URL: <non-string>")
    try:
        parts = urllib.parse.urlparse(url)
    except ValueError as exc:
        raise UnsafeUrl(f"invalid URL: {url[:120]}") from exc
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise UnsafeUrl(f"only public http(s) URLs are fetched: {url[:120]}")
    root = f"{parts.scheme}://{parts.netloc}"
    cached = _robots.get(root)
    if cached is None or time.time() - cached[0] > ROBOTS_TTL_S:
        rp: urllib.robotparser.RobotFileParser | None = None
        reachable = True
        try:
            code, text, _ = _default_fetch(root + "/robots.txt", timeout=10.0)
            if code == 200:
                rp = urllib.robotparser.RobotFileParser()
                rp.parse(text.lstrip("\ufeff").splitlines())
            elif code >= 500:
                reachable = False
        except UnsafeUrl:
            raise                       # not a robots question: the address itself is off limits
        except Exception:
            reachable = False
        cached = (time.time(), rp, reachable)
        _robots[root] = cached
    _, rp, reachable = cached
    if not reachable:
        return False
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


class _Parser(HTMLParser):
    def __init__(self, page_domain: str):
        super().__init__(convert_charrefs=True)
        self.page_domain = page_domain
        self.skip = 0
        self.in_title = self.in_h1 = self.in_ld = False
        self.in_heading: str | None = None
        self.heading_buf: list[str] = []
        self.sections: list[dict[str, Any]] = []
        self._cur_section: dict[str, Any] | None = None
        self.title, self.h1, self.ld_buf = [], [], []
        self.ld_blocks: list[str] = []
        self.text: list[str] = []
        self.meta: dict[str, str] = {}
        self.canonical = ""
        self.has_c2pa_hint = False
        self.counts = {"h1": 0, "h2": 0, "h3": 0, "img": 0, "img_no_alt": 0, "internal": 0,
                       "external": 0, "table": 0, "list": 0, "video": 0}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self.in_ld, self.ld_buf = True, []
        if tag in SKIP:
            self.skip += 1
        if tag == "title":
            self.in_title = True
        elif tag in ("h1", "h2", "h3"):
            self.counts[tag] += 1
            self.in_h1 = tag == "h1" and not self.h1
            if tag in ("h2", "h3"):
                self.in_heading = tag
                self.heading_buf = []
        elif tag == "img":
            self.counts["img"] += 1
            if not (a.get("alt") or "").strip():
                self.counts["img_no_alt"] += 1
            if any("c2pa" in k.lower() or "content-credentials" in k.lower() for k in a):
                self.has_c2pa_hint = True
        elif tag == "table":
            self.counts["table"] += 1
            if self._cur_section is not None:
                self._cur_section["has_table"] = True
        elif tag in ("ul", "ol"):
            self.counts["list"] += 1
            if self._cur_section is not None:
                self._cur_section["has_list"] = True
        elif tag in ("video", "iframe") and (tag == "video" or "youtube" in (a.get("src") or "")):
            self.counts["video"] += 1
        elif tag == "a" and a.get("href"):
            href = a["href"]
            if href.startswith(("#", "mailto:", "tel:", "javascript:")):
                return
            d = domain_of(href) if "//" in href else self.page_domain
            self.counts["internal" if d == self.page_domain else "external"] += 1
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key:
                self.meta[key] = a.get("content") or ""
                if "c2pa" in key or "provenance" in key:
                    self.has_c2pa_hint = True
        elif tag == "link" and "canonical" in (a.get("rel") or "").lower():
            self.canonical = a.get("href") or ""

    def handle_endtag(self, tag):
        if tag == "script" and self.in_ld:
            self.in_ld = False
            self.ld_blocks.append("".join(self.ld_buf))
        if tag in SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False
        elif tag == "h1":
            self.in_h1 = False
        elif tag in ("h2", "h3") and self.in_heading == tag:
            heading_text = " ".join("".join(self.heading_buf).split())
            self._cur_section = {"level": tag, "heading": heading_text, "text": [], "has_table": False, "has_list": False}
            self.sections.append(self._cur_section)
            self.in_heading = None
            self.heading_buf = []

    def handle_data(self, data):
        if self.in_ld:
            self.ld_buf.append(data)
            return
        if self.in_title:
            self.title.append(data)
            return                      # the <title> is not body copy
        if self.skip:
            return
        if self.in_h1:
            self.h1.append(data)
        if self.in_heading:
            self.heading_buf.append(data)
        elif self._cur_section is not None:
            self._cur_section["text"].append(data)
        self.text.append(data)


def _ld_types(node: Any, found: set[str]) -> None:
    if isinstance(node, dict):
        t = node.get("@type")
        for v in (t if isinstance(t, list) else [t]):
            if isinstance(v, str):
                found.add(v)
        for v in node.values():
            _ld_types(v, found)
    elif isinstance(node, list):
        for v in node:
            _ld_types(v, found)


def _ld_value(node: Any, key: str) -> str:
    if isinstance(node, dict):
        if isinstance(node.get(key), str):
            return node[key]
        for v in node.values():
            got = _ld_value(v, key)
            if got:
                return got
    elif isinstance(node, list):
        for v in node:
            got = _ld_value(v, key)
            if got:
                return got
    return ""


def _ld_has_key(node: Any, key: str) -> bool:
    if isinstance(node, dict):
        return bool(node.get(key)) or any(_ld_has_key(v, key) for v in node.values())
    if isinstance(node, list):
        return any(_ld_has_key(v, key) for v in node)
    return False


def _ld_same_as(node: Any, out: list[str]) -> None:
    if isinstance(node, dict):
        sa = node.get("sameAs")
        if isinstance(sa, str) and sa.strip():
            out.append(sa.strip())
        elif isinstance(sa, list):
            for item in sa:
                if isinstance(item, str) and item.strip():
                    out.append(item.strip())
        for v in node.values():
            _ld_same_as(v, out)
    elif isinstance(node, list):
        for v in node:
            _ld_same_as(v, out)


_SENTENCE_SPLIT = re.compile(r"[.!?]+(?:\s+|$)")


def _passage_metrics(sections: list[dict[str, Any]]) -> dict[str, Any]:
    """2027 GEO passage-level RAG extractability & v4.8 L4-909 depth metrics across H2/H3 sections."""
    chunks = []
    answer_ready = 0
    total_facts = 0
    single_sentence_sections = 0
    sentence_lengths: list[int] = []
    for sec in sections:
        body = " ".join(" ".join(sec["text"]).split())
        words = WORD.findall(body)
        wc = len(words)
        if wc == 0:
            continue
        sentences = [s.strip() for s in _SENTENCE_SPLIT.split(body) if WORD.findall(s)]
        sc = len(sentences)
        if sc <= 1:
            single_sentence_sections += 1
        for s in sentences:
            sentence_lengths.append(len(WORD.findall(s)))
        facts = len(FACT_NUM.findall(body))
        total_facts += facts
        # RAG optimal chunk: 25-450 words, backed by a concrete fact/number or structured table/list
        extractable = (25 <= wc <= 450) and (facts > 0 or sec["has_table"] or sec["has_list"])
        if extractable:
            answer_ready += 1
        chunks.append({
            "heading": sec["heading"][:120],
            "level": sec["level"],
            "word_count": wc,
            "sentence_count": sc,
            "fact_count": facts,
            "has_table": sec["has_table"],
            "has_list": sec["has_list"],
            "extractable": extractable,
        })
    n = len(chunks)
    single_ratio = round(single_sentence_sections / n, 3) if n else 0.0
    if len(sentence_lengths) >= 2:
        mean_sl = sum(sentence_lengths) / len(sentence_lengths)
        std_sl = round((sum((x - mean_sl) ** 2 for x in sentence_lengths) / len(sentence_lengths)) ** 0.5, 2)
    else:
        std_sl = 0.0
    return {
        "section_count": n,
        "extractable_sections": answer_ready,
        "extractability_ratio": round(answer_ready / n, 3) if n else 0.0,
        "single_sentence_section_ratio": single_ratio,
        "sentence_len_std_words": std_sl,
        "l4_909_depth_passed": (single_ratio <= 0.20) if n else True,
        "fact_signals": total_facts,
        "avg_section_words": round(sum(c["word_count"] for c in chunks) / n, 1) if n else 0.0,
        "headings": [c["heading"] for c in chunks[:25]],
    }


def parse_html(url: str, html: str) -> dict[str, Any]:
    p = _Parser(domain_of(url))
    p.feed(html)
    types: set[str] = set()
    docs = []
    for block in p.ld_blocks:
        try:
            docs.append(json.loads(block))
        except ValueError:
            continue
    _ld_types(docs, types)
    same_as: list[str] = []
    _ld_same_as(docs, same_as)
    same_as = list(dict.fromkeys(same_as))
    deprecated_schema = sorted(types & DEPRECATED_SCHEMA_TYPES)
    entity_anchors = sorted(types & ENTITY_ANCHOR_TYPES)
    passages = _passage_metrics(p.sections)
    title = " ".join("".join(p.title).split())
    desc = p.meta.get("description", "")
    robots_meta = p.meta.get("robots", "")
    return {
        "title": title, "title_length": len(title),
        "meta_description": desc, "meta_description_length": len(desc),
        "h1": " ".join("".join(p.h1).split()),
        "h1_count": p.counts["h1"], "h2_count": p.counts["h2"], "h3_count": p.counts["h3"],
        "word_count": len(WORD.findall(" ".join(p.text))),
        "images": p.counts["img"], "images_missing_alt": p.counts["img_no_alt"],
        "internal_links": p.counts["internal"], "external_links": p.counts["external"],
        "tables": p.counts["table"], "lists": p.counts["list"], "videos": p.counts["video"],
        "schema_types": sorted(types),
        "deprecated_schema_types": deprecated_schema,
        "entity_anchor_types": entity_anchors,
        "has_entity_id": _ld_has_key(docs, "@id"),
        "same_as_links": same_as[:20],
        "has_profile_page": "ProfilePage" in types,
        "has_c2pa_provenance": p.has_c2pa_hint,
        "has_max_image_preview_large": "max-image-preview:large" in robots_meta.lower().replace(" ", ""),
        "passages": passages,
        "has_author": bool(p.meta.get("author") or _ld_has_key(docs, "author") or "Person" in types),
        "date_published": p.meta.get("article:published_time") or _ld_value(docs, "datePublished"),
        "date_modified": p.meta.get("article:modified_time") or _ld_value(docs, "dateModified"),
        "canonical": p.canonical,
        "has_open_graph": "og:title" in p.meta,
        "robots_meta": robots_meta,
        "html_bytes": len(html.encode("utf-8")),
    }


def audit_url(url: str) -> dict[str, Any]:
    base: dict[str, Any] = {"url": url, "domain": domain_of(url), "status": "ok", "status_code": None}
    try:
        if not allowed_by_robots(url):
            return {**base, "status": "blocked_by_robots"}
        code, html, final = FETCH(url)
        if final and final != url and not allowed_by_robots(final):
            X_ROBOTS.pop(final, None)
            return {**base, "status": "blocked_by_robots", "status_code": code, "final_url": final}
    except UnsafeUrl as exc:
        return {**base, "status": "blocked_unsafe_url", "detail": str(exc)[:200]}
    except Exception as exc:
        return {**base, "status": "fetch_error", "detail": str(exc)[:200]}
    base.update({"status_code": code, "final_url": final})
    if not (200 <= code < 300) or not html:
        return {**base, "status": "http_error"}
    result = {**base, **parse_html(final, html)}
    header = X_ROBOTS.pop(final, "")
    result["x_robots_tag"] = header
    if header:                                   # the header counts exactly like the meta tag
        result["robots_meta"] = ", ".join(x for x in (result.get("robots_meta"), header) if x)
    return result
