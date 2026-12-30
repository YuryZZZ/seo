"""Whole-site audit for any website. The site is a parameter, so nothing here is tied to
one project. URLs come only from the sitemaps the site publishes (robots.txt Sitemap
lines, then /sitemap.xml). Each page is measured with page_audit.audit_url, and the
site-level issues are summarised from those measurements. Nothing is guessed: a sitemap
or page that cannot be read is recorded in `errors`."""
from __future__ import annotations

import ipaddress
import math
import re
import statistics
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from typing import TYPE_CHECKING, Any

from . import page_audit
from .page_audit import domain_of

if TYPE_CHECKING:
    from .store import Store

SLEEP = time.sleep                  # tests replace this hook; never call time.sleep directly
MAX_CHILD_SITEMAPS = 50
TITLE_MAX = 60
META_MAX = 160
THIN_WORDS = 300
EXAMPLES = 5
ISSUE_NAMES = [
    "missing_title", "title_too_long", "missing_meta_description", "meta_description_too_long",
    "missing_h1", "multiple_h1", "thin_content", "no_structured_data", "no_author", "no_dates",
    "images_missing_alt", "no_open_graph", "noindex", "nosnippet", "canonical_points_elsewhere",
    "non_200", "blocked_by_robots", "blocked_unsafe_url",
]
# Statuses that get their own issue key instead of being counted under non_200.
_BLOCKED_ISSUES = {"blocked_by_robots": "blocked_by_robots", "blocked_unsafe_url": "blocked_unsafe_url"}
_XML_DECL = re.compile(r"^\ufeff?\s*<\?xml[^>]*\?>")
_NON_HTTP_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+-]*:(?!\d+(?:[/?#]|$))")
_HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_NUMERIC_LABEL_RE = re.compile(r"^(?:0[xX][0-9a-fA-F]+|[0-9]+)$")
_DISALLOWED_HOST_SUFFIXES = (".localhost", ".local", ".internal")


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        if not _is_public_ip(ip.ipv4_mapped):
            return False
    return bool(
        ip.is_global
        and not (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        )
    )


def _is_valid_public_host(host: str | None) -> bool:
    if not isinstance(host, str):
        return False
    h = host.strip().lower().rstrip(".")
    if not h or len(h) > 253 or "%" in h:
        return False
    if h == "localhost" or h.endswith(_DISALLOWED_HOST_SUFFIXES):
        return False
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        ip = None
    if ip is not None:
        return _is_public_ip(ip)
    if "." not in h:
        return False
    labels = h.split(".")
    if all(_NUMERIC_LABEL_RE.match(lbl) for lbl in labels):
        return False
    if _NUMERIC_LABEL_RE.match(labels[-1]):
        return False
    return all(_HOST_LABEL_RE.match(lbl) is not None for lbl in labels)


def _parse_valid_http_url(url: Any) -> urllib.parse.ParseResult | None:
    if not isinstance(url, str):
        return None
    u = url.strip()
    if not u or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in u):
        return None
    try:
        parts = urllib.parse.urlparse(u)
        scheme = parts.scheme.lower()
        if scheme not in ("http", "https"):
            return None
        if not parts.netloc or parts.username is not None or parts.password is not None:
            return None
        port = parts.port
        host = parts.hostname
    except ValueError:
        return None
    if port is not None and not (1 <= port <= 65535):
        return None
    if not _is_valid_public_host(host):
        return None
    return parts


def _finite_num(v: Any) -> int | float | None:
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        f = float(v)
    except (ValueError, OverflowError):
        return None
    return v if math.isfinite(f) else None


def _root(site: str) -> str:
    if not isinstance(site, str):
        raise ValueError("invalid or unsafe site URL")
    s = site.strip()
    if not s:
        raise ValueError("empty site URL")
    if "://" not in s and not _NON_HTTP_SCHEME_RE.match(s):
        s = "https://" + s
    p = _parse_valid_http_url(s)
    if p is None:
        raise ValueError(f"invalid or unsafe site URL: {s[:120]}")
    return f"{p.scheme.lower()}://{p.netloc}"


def _fetch(url: str, errors: list[str]) -> str | None:
    try:
        code, text, _final = page_audit.FETCH(url)
    except Exception as exc:
        errors.append(f"{url}: fetch failed ({str(exc)[:120]})")
        return None
    if code != 200 or not text:
        errors.append(f"{url}: HTTP {code}" + ("" if text else " with empty body"))
        return None
    return text


def _robots_sitemaps(text: str) -> list[str]:
    out: list[str] = []
    if not isinstance(text, str):
        return out
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if not sep or key.strip().lower() != "sitemap":
            continue
        v = value.strip()
        if v.lower().startswith(("http://", "https://")) and v not in out:
            out.append(v)
    return out


def _local(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower()


def _parse_sitemap(text: str) -> tuple[str, list[str]]:
    """Return ('sitemapindex', child sitemap locs) or ('urlset', page locs).
    Namespace-agnostic. Raises ET.ParseError or ValueError for anything else."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty sitemap")
    cleaned = _XML_DECL.sub("", text.lstrip("\ufeff"), count=1).strip()
    if not cleaned:
        raise ValueError("empty sitemap")
    if "<!entity" in cleaned.lower():
        raise ValueError("XML entities are not allowed in sitemaps")
    root = ET.fromstring(cleaned)
    kind = _local(root.tag)
    if kind not in ("sitemapindex", "urlset"):
        raise ValueError(f"root element <{kind}> is not a sitemap")
    entry_tag = "sitemap" if kind == "sitemapindex" else "url"
    locs: list[str] = []
    for entry in root:
        if _local(entry.tag) != entry_tag:
            continue
        for node in entry:
            if _local(node.tag) == "loc" and isinstance(node.text, str) and node.text.strip():
                locs.append(node.text.strip())
                break
    return kind, locs


def _same_site(url: str, domain: str) -> bool:
    if not domain or _parse_valid_http_url(url) is None:
        return False
    try:
        return domain_of(url.strip()) == domain
    except (ValueError, TypeError):
        return False


def discover_urls(site: str, limit: int = 500) -> dict[str, Any]:
    """Collect the same-domain page URLs a site lists in its XML sitemaps.

    Returns {"site", "sitemaps" (sitemaps read successfully), "urls" (unique, same domain,
    at most `limit`), "truncated" (True when URLs or child sitemaps were left out),
    "errors" (everything that could not be read or was skipped)}."""
    try:
        root = _root(site)
    except ValueError as exc:
        return {"site": site.strip() if isinstance(site, str) else "", "sitemaps": [], "urls": [],
                "truncated": False, "errors": [str(exc)]}
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 500
    domain = domain_of(root)
    errors: list[str] = []
    robots = _fetch(root + "/robots.txt", errors)
    seeds = _robots_sitemaps(robots) if robots else []
    if not seeds:
        reason = "robots.txt has no Sitemap line" if robots else "robots.txt unavailable"
        errors.append(f"{reason}; trying {root}/sitemap.xml")
        seeds = [root + "/sitemap.xml"]

    queue: list[tuple[str, bool]] = [(u, False) for u in seeds]
    seen: set[str] = set()
    sitemaps: list[str] = []
    urls: list[str] = []
    url_seen: set[str] = set()
    child_count = 0
    truncated = False
    while queue and not truncated:
        sm_url, is_child = queue.pop(0)
        if not isinstance(sm_url, str):
            continue
        sm_url = sm_url.strip()
        if not sm_url or sm_url in seen:
            continue
        seen.add(sm_url)
        sm_parts = _parse_valid_http_url(sm_url)
        if sm_parts is None:
            errors.append(f"{sm_url}: invalid or unsafe sitemap URL skipped")
            continue
        if not _same_site(sm_url, domain):
            errors.append(f"{sm_url}: sitemap on another host skipped")
            continue
        if sm_parts.path.lower().endswith(".gz"):
            errors.append(f"{sm_url}: gzip sitemap skipped (compressed sitemaps are not read)")
            continue
        if is_child:
            if child_count >= MAX_CHILD_SITEMAPS:
                errors.append(f"child sitemap limit ({MAX_CHILD_SITEMAPS}) reached; {sm_url} not read")
                truncated = True
                continue
            child_count += 1
        text = _fetch(sm_url, errors)
        if text is None:
            continue
        try:
            kind, locs = _parse_sitemap(text)
        except (ET.ParseError, ValueError, TypeError) as exc:
            errors.append(f"{sm_url}: not a valid sitemap ({str(exc)[:120]})")
            continue
        sitemaps.append(sm_url)
        if kind == "sitemapindex":
            queue.extend((loc, True) for loc in locs)
            continue
        for loc in locs:
            if _parse_valid_http_url(loc) is None:
                errors.append(f"{loc}: invalid or unsafe URL skipped")
                continue
            if loc in url_seen or not _same_site(loc, domain):
                continue
            url_seen.add(loc)
            urls.append(loc)
            if len(urls) > limit:
                truncated = True
                break
    del urls[limit:]
    return {"site": root, "sitemaps": sitemaps, "urls": urls, "truncated": truncated, "errors": errors}


def _page_issues(a: dict[str, Any]) -> list[str]:
    found: list[str] = []
    title = a.get("title").strip() if isinstance(a.get("title"), str) else ""
    title_len = _finite_num(a.get("title_length"))
    if title_len is None:
        title_len = len(title)
    if not title:
        found.append("missing_title")
    elif title_len > TITLE_MAX:
        found.append("title_too_long")
    desc = a.get("meta_description").strip() if isinstance(a.get("meta_description"), str) else ""
    desc_len = _finite_num(a.get("meta_description_length"))
    if desc_len is None:
        desc_len = len(desc)
    if not desc:
        found.append("missing_meta_description")
    elif desc_len > META_MAX:
        found.append("meta_description_too_long")
    h1 = _finite_num(a.get("h1_count"))
    if h1 == 0:
        found.append("missing_h1")
    elif h1 is not None and h1 > 1:
        found.append("multiple_h1")
    wc = _finite_num(a.get("word_count"))
    if wc is not None and wc < THIN_WORDS:
        found.append("thin_content")
    if not a.get("schema_types"):
        found.append("no_structured_data")
    if not a.get("has_author"):
        found.append("no_author")
    if not (a.get("date_published") or a.get("date_modified")):
        found.append("no_dates")
    missing_alt = _finite_num(a.get("images_missing_alt"))
    if missing_alt is not None and missing_alt > 0:
        found.append("images_missing_alt")
    if not a.get("has_open_graph"):
        found.append("no_open_graph")
    robots = a.get("robots_meta").lower() if isinstance(a.get("robots_meta"), str) else ""
    if "noindex" in robots:
        found.append("noindex")
    if "nosnippet" in robots:
        found.append("nosnippet")
    canonical = a.get("canonical").strip() if isinstance(a.get("canonical"), str) else ""
    if canonical:
        base_url = a.get("final_url") if isinstance(a.get("final_url"), str) and a.get("final_url") else (
            a.get("url") if isinstance(a.get("url"), str) else ""
        )
        try:
            served = urllib.parse.urlparse(base_url).netloc.lower()
            canon_host = urllib.parse.urlparse(urllib.parse.urljoin(base_url, canonical)).netloc.lower()
        except ValueError:
            served, canon_host = "", ""
        # www vs non-www counts as a mismatch on purpose: they are different hosts to a crawler
        if canon_host and canon_host != served:
            found.append("canonical_points_elsewhere")
    return found


def _duplicates(ok: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    groups: dict[str, list[str]] = {}
    shown: dict[str, str] = {}
    for a in ok:
        val = a.get(key)
        raw = " ".join(val.split()) if isinstance(val, str) else ""
        if not raw:
            continue
        norm = raw.lower()          # case and spacing differences still count as the same copy
        groups.setdefault(norm, []).append(a.get("url", ""))
        shown.setdefault(norm, raw)
    return [{"value": shown[n], "urls": urls} for n, urls in groups.items() if len(urls) > 1]


def _median(ok: list[dict[str, Any]], key: str) -> float | None:
    vals = [v for a in ok if (v := _finite_num(a.get(key))) is not None]
    return statistics.median(vals) if vals else None


def summarise(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure function over audit dicts. Content checks use pages with status 'ok' only.
    Robots and unsafe-URL blocks have their own keys; every other non-ok status is counted
    under non_200."""
    valid = [a for a in results if isinstance(a, dict)]
    ok = [a for a in valid if a.get("status") == "ok"]
    found: dict[str, list[str]] = {name: [] for name in ISSUE_NAMES}
    for a in ok:
        url = a.get("url", "")
        for name in _page_issues(a):
            found[name].append(url)
    for a in valid:
        status = a.get("status")
        if status == "ok":
            continue
        key = _BLOCKED_ISSUES.get(status, "non_200") if isinstance(status, str) else "non_200"
        found[key].append(a.get("url", ""))
    return {
        "pages": len(valid),
        "by_status": dict(Counter(a.get("status") if isinstance(a.get("status"), str) else "unknown" for a in valid)),
        "issues": {name: {"count": len(urls), "examples": urls[:EXAMPLES]} for name, urls in found.items()},
        "duplicates": {"titles": _duplicates(ok, "title"),
                       "meta_descriptions": _duplicates(ok, "meta_description")},
        "medians": {key: _median(ok, key) for key in ("word_count", "h2_count", "internal_links")},
    }


def audit_site(site: str, limit: int = 200, delay_s: float = 1.0, store: Store | None = None) -> dict[str, Any]:
    """Discover the site's URLs, audit each one (pausing delay_s between pages), optionally
    save every audit to `store`, and return the discovery fields plus the summary."""
    found = discover_urls(site, limit)
    results: list[dict[str, Any]] = []
    for i, url in enumerate(found["urls"]):
        if i and delay_s > 0:
            SLEEP(delay_s)
        audit = page_audit.audit_url(url)
        results.append(audit)
        if store is not None:
            store.save_audit(audit)
    return {"site": found["site"], "sitemaps": found["sitemaps"], "truncated": found["truncated"],
            "errors": found["errors"], "audited": len(results), "summary": summarise(results),
            "results": results}
