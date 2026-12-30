"""AI-search visibility for any site: can AI crawlers reach it, can they read the
page without JavaScript, and is the site actually cited in AI answers."""
from __future__ import annotations

import re
import urllib.parse
import urllib.robotparser
from collections import Counter
from typing import Any

from . import page_audit
from .page_audit import audit_url, domain_of
from .registry import Registry
from .store import Store

# (robots.txt token, operator, role). Roles:
#   search   - builds the index AI answers cite from; blocking removes you from those answers
#   user     - fetches a page when a person asks the assistant about it
#   training - collects model training data; blocking is a business choice, not a visibility loss
AI_BOTS: list[tuple[str, str, str]] = [
    ("Googlebot", "Google (Search, AI Overviews, AI Mode)", "search"),
    ("Bingbot", "Microsoft (Bing, Copilot)", "search"),
    ("OAI-SearchBot", "OpenAI (ChatGPT search)", "search"),
    ("Claude-SearchBot", "Anthropic (Claude search)", "search"),
    ("PerplexityBot", "Perplexity", "search"),
    ("DuckAssistBot", "DuckDuckGo (AI answers)", "search"),
    ("ChatGPT-User", "OpenAI", "user"),
    ("Claude-User", "Anthropic", "user"),
    ("Perplexity-User", "Perplexity", "user"),
    ("GPTBot", "OpenAI", "training"),
    ("ClaudeBot", "Anthropic", "training"),
    ("Google-Extended", "Google (Gemini training control token)", "training"),
    ("Applebot-Extended", "Apple (training control token)", "training"),
    ("Meta-ExternalAgent", "Meta", "training"),
    ("CCBot", "Common Crawl", "training"),
]


def _safe_urlparse(url: Any) -> urllib.parse.ParseResult | None:
    if not isinstance(url, str):
        return None
    s = url.strip()
    if not s:
        return None
    try:
        p = urllib.parse.urlparse(s)
        _ = p.hostname
        _ = p.port
        return p
    except ValueError:
        return None


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        return domain_of(value.strip())
    except (ValueError, TypeError):
        return ""


def _root(site: Any) -> str:
    if not isinstance(site, str):
        return ""
    s = site.strip()
    if not s:
        return ""
    if "//" not in s:
        s = "https://" + s
    p = _safe_urlparse(s)
    if p is None or not p.scheme or not p.netloc:
        return ""
    return f"{p.scheme}://{p.netloc}"


def check_llms_txt(site: str) -> dict[str, Any]:
    """Informational-only check for /llms.txt and /llms-full.txt discoverability (flags 5xx only)."""
    root = _root(site)
    out: dict[str, Any] = {
        "site": root, "informational_only": True, "llms_txt": False, "llms_full_txt": False,
        "llms_txt_bytes": 0, "links": 0, "server_errors": [],
    }
    if not root:
        return out
    for key, path in (("llms_txt", "/llms.txt"), ("llms_full_txt", "/llms-full.txt")):
        try:
            code, text, _ = page_audit.FETCH(root + path)
        except Exception:
            continue
        if isinstance(code, int) and code >= 500:
            out["server_errors"].append({"path": path, "status_code": code})
            continue
        if code == 200 and text.strip():
            # Reject HTML fallback pages served with 200
            head = text.lstrip()[:60].lower()
            if head.startswith(("<!doctype html", "<html")):
                continue
            out[key] = True
            if key == "llms_txt":
                out["llms_txt_bytes"] = len(text.encode("utf-8"))
                out["links"] = len(re.findall(r"\]\(https?://", text))
    return out


_USER_AGENT_RE = re.compile(
    r"^[ \t]*user-agent[ \t]*:[ \t]*([^\s#]+)[ \t]*(?:#.*)?$",
    re.IGNORECASE,
)


def _named_user_agents(lines: list[str]) -> set[str]:
    """Return lowercased User-agent tokens explicitly named on whole lines in robots.txt."""
    named: set[str] = set()
    for line in lines:
        m = _USER_AGENT_RE.match(line)
        if m:
            named.add(m.group(1).lower())
    return named


def ai_crawler_access(site: str, path: str = "/") -> dict[str, Any]:
    """Read the site's robots.txt and report which AI crawlers may fetch `path`, plus /llms.txt."""
    root = _root(site)
    llms = check_llms_txt(root)
    if not root:
        return {"site": "", "status": "blocked_unsafe_url", "detail": "malformed or unsafe site URL", "llms_txt": llms}
    try:
        code, text, _ = page_audit.FETCH(root + "/robots.txt")
    except page_audit.UnsafeUrl as exc:
        return {"site": root, "status": "blocked_unsafe_url", "detail": str(exc)[:200], "llms_txt": llms}
    except Exception as exc:
        return {"site": root, "status": "fetch_error", "detail": str(exc)[:200], "llms_txt": llms}
    if code == 404 or (code == 200 and not text.strip()):
        rows = [{"bot": b, "operator": o, "role": r, "allowed": True, "named_in_robots": False} for b, o, r in AI_BOTS]
        return {"site": root, "status": "no_robots_txt", "bots": rows, "blocked_search": [],
                "blocked_user": [], "blocked_training": [], "sitemaps": [], "llms_txt": llms}
    if code != 200:
        return {"site": root, "status": "http_error", "status_code": code, "llms_txt": llms}
    lines = text.lstrip("\ufeff").splitlines()
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(lines)
    named = _named_user_agents(lines)
    rows = []
    for bot, operator, role in AI_BOTS:
        rows.append({"bot": bot, "operator": operator, "role": role,
                     "allowed": rp.can_fetch(bot, root + path),
                     "named_in_robots": bot.lower() in named})
    blocked = lambda role: [r["bot"] for r in rows if r["role"] == role and not r["allowed"]]
    return {"site": root, "status": "ok", "bots": rows, "blocked_search": blocked("search"),
            "blocked_user": blocked("user"), "blocked_training": blocked("training"),
            "sitemaps": list(rp.site_maps() or []), "llms_txt": llms}


def ai_readiness(url: str) -> dict[str, Any]:
    """Page-level 2027 SEO/GEO checks that matter for being retrieved and cited by AI answers.
    Every check carries its evidence; nothing is scored on guesswork."""
    try:
        a = audit_url(url)
    except ValueError:
        return {"url": url, "status": "invalid_url", "checks": []}
    if a.get("status") != "ok":
        return {"url": url, "status": a.get("status"), "checks": []}
    robots_meta = (a.get("robots_meta") or "").lower()
    final_parsed = _safe_urlparse(a.get("final_url") or url)
    canon_parsed = _safe_urlparse(a.get("canonical") or "")
    final_host = final_parsed.netloc.lower() if final_parsed is not None else ""
    canon_host = canon_parsed.netloc.lower() if canon_parsed is not None else ""
    types = a.get("schema_types", [])
    deprecated = a.get("deprecated_schema_types", [])
    entity_anchors = a.get("entity_anchor_types", [])
    same_as = a.get("same_as_links", [])
    passages = a.get("passages") or {}
    checks = [
        ("content_in_raw_html", a["word_count"] >= 300,
         f"{a['word_count']} words readable without JavaScript",
         "AI fetchers mostly do not run JavaScript; main content must be in the server HTML."),
        ("indexable", "noindex" not in robots_meta, robots_meta or "no robots meta",
         "A noindex page cannot be retrieved."),
        ("snippets_allowed", "nosnippet" not in robots_meta and "max-snippet:0" not in robots_meta,
         robots_meta or "no robots meta", "Snippet restrictions also keep the page out of AI answers."),
        ("structured_data", bool(types), ", ".join(types) or "none found in server HTML",
         "Entity markup (Organization, Person, Article, Product, LocalBusiness) helps identify who is speaking."),
        ("no_deprecated_schema", not deprecated,
         "none" if not deprecated else f"deprecated: {', '.join(deprecated)}",
         "Google retired FAQPage/ClaimReview/CourseInfo/SpecialAnnouncement rich results; keep schema clean."),
        ("entity_identity_anchored", bool(entity_anchors) or bool(same_as),
         f"anchors={', '.join(entity_anchors) or 'none'}; sameAs={len(same_as)}",
         "2027 Entity SEO relies on Organization/Person/ProfilePage schema linked via sameAs."),
        ("author_identified", bool(a.get("has_author")), "author markup present" if a.get("has_author") else "none",
         "A named author or organisation supports E-E-A-T trust signals."),
        ("dated", bool(a.get("date_modified") or a.get("date_published")),
         a.get("date_modified") or a.get("date_published") or "no dates",
         "Dates let engines judge freshness."),
        ("canonical_matches_host", not canon_host or canon_host == final_host,
         f"canonical host '{canon_host or 'none'}' vs served host '{final_host}'",
         "A canonical pointing at a different host splits signals."),
        ("descriptive_headings", a["h2_count"] >= 3, f"{a['h2_count']} subheadings",
         "Sub-questions answered under clear headings match how AI Mode query fan-out works."),
        ("rag_passage_extractability", passages.get("extractability_ratio", 0.0) >= 0.4,
         f"{passages.get('extractable_sections', 0)}/{passages.get('section_count', 0)} sections extractable "
         f"({passages.get('fact_signals', 0)} factual/numeric signals)",
         "AI engines retrieve 40-450 word passages backed by concrete facts, numbers, lists, or tables."),
    ]
    out = [{"check": n, "passed": bool(p), "evidence": e, "why": w} for n, p, e, w in checks]
    return {"url": url, "status": "ok", "passed": sum(c["passed"] for c in out), "total": len(out), "checks": out}


_REDIRECT_HOSTS = ("vertexaisearch.cloud.google.com",)
_DOMAINISH = re.compile(r"^[a-z0-9][a-z0-9.\-]*\.[a-z]{2,}$")


def citation_domains(urls: list[str], titles: list[str] | None = None) -> list[str]:
    """Domain per cited URL. Gemini returns redirect links whose title carries the real
    source domain; use the title there, otherwise the URL's own host."""
    out = []
    for i, url in enumerate(urls):
        d = _safe_domain_of(url)
        title = (titles[i] if titles and i < len(titles) else "").strip().lower()
        if d.endswith(_REDIRECT_HOSTS) and _DOMAINISH.match(title):
            d = title[4:] if title.startswith("www.") else title
        out.append(d)
    return out


def _brand_tokens(own_domain: str) -> list[str]:
    host = _safe_domain_of(own_domain)
    if not host:
        return []
    stem = host.split(".")[0]
    parts = [p for p in re.split(r"[-_]+", stem) if len(p) >= 3 and not p.isdigit()]
    tokens = [host]
    if len(stem) >= 4:
        tokens.append(stem)
    if len(parts) >= 2:
        tokens.append(" ".join(parts))
    return list(dict.fromkeys(tokens))


def brand_mentioned(answer: str, own_domain: str) -> bool:
    """True when the AI answer text mentions the own brand/domain even if not hyperlinked."""
    low = (answer or "").lower()
    return any(tok in low for tok in _brand_tokens(own_domain))


def expand_fanout_queries(keyword: str, country: str = "") -> list[str]:
    """Deterministic vertical-neutral AI Mode query fan-out lattice (>=5 sub-queries,
    zero hardcoded country or industry terms) matching Waterfall v4.8 L2-902."""
    kw = " ".join((keyword or "").strip().split())
    if not kw:
        return []
    return [
        f"{kw} cost and pricing factors",
        f"{kw} process and timeline",
        f"{kw} common mistakes and risks",
        f"{kw} vs alternatives",
        f"{kw} key requirements and specifications",
    ]


def citation_check(store: Store, reg: Registry, queries: list[str], own_domain: str) -> dict[str, Any]:
    """Ask each configured answer engine every query and record who gets cited and mentioned.
    Unbound engines are explicitly marked `provider_unbound` (never reported as 0% share)."""
    own = _safe_domain_of(own_domain)
    all_engines = reg.answer_engines()
    engines = [e for e in all_engines if e.is_configured()]
    unbound = {e.name: "provider_unbound" for e in all_engines if not e.is_configured()}
    if not engines:
        return {"status": "not_configured", "detail": "no AI answer engine configured",
                "queries": len(queries), "missing_data": unbound}
    summary: dict[str, Any] = {"status": "ok", "own_domain": own, "engines": {}, "missing_data": unbound}
    for eng in engines:
        cited_in, mentioned_in, errors = 0, 0, 0
        for q in queries:
            try:
                res = eng.ask(q)
            except Exception as exc:
                store.save_ai_answer(q, eng.engine, eng.name, "error", str(exc)[:300], [], own)
                errors += 1
                continue
            doms = citation_domains(res["citations"], res.get("citation_titles"))
            ans = res.get("answer", "")[:2000]
            store.save_ai_answer(q, eng.engine, eng.name, "ok", ans, res["citations"], own, doms)
            if own in doms:
                cited_in += 1
            if brand_mentioned(ans, own):
                mentioned_in += 1
        done = len(queries) - errors
        summary["engines"][eng.engine] = {"queries_answered": done, "errors": errors, "own_cited_in": cited_in,
                                          "own_citation_share": round(cited_in / done, 3) if done else None}
    return summary


def citation_report(store: Store, own_domain: str, site_domain: str | None = None) -> dict[str, Any]:
    own = _safe_domain_of(own_domain)
    sdom = store.scope_domain(site_domain)
    if sdom:
        rows = store.query(
            "SELECT a.engine, a.query, c.domain, c.position FROM ai_citations c JOIN ai_answers a ON a.id = c.answer_id "
            "WHERE a.id IN (SELECT MAX(id) FROM ai_answers WHERE status='ok' AND site_domain=? GROUP BY engine, query)",
            (sdom,))
    else:
        rows = store.query(
            "SELECT a.engine, a.query, c.domain, c.position FROM ai_citations c JOIN ai_answers a ON a.id = c.answer_id "
            "WHERE a.id IN (SELECT MAX(id) FROM ai_answers WHERE status='ok' GROUP BY engine, query)")
    out: dict[str, Any] = {}
    for engine in sorted({r["engine"] for r in rows}):
        er = [r for r in rows if r["engine"] == engine]
        queries = sorted({r["query"] for r in er})
        own_q = sorted({r["query"] for r in er if r["domain"] == own})
        domains = Counter()
        for q in queries:
            for d in {r["domain"] for r in er if r["query"] == q}:
                domains[d] += 1
        out[engine] = {"queries": len(queries), "own_cited_in": len(own_q),
                       "own_citation_share": round(len(own_q) / len(queries), 3) if queries else None,
                       "queries_without_own_citation": [q for q in queries if q not in own_q],
                       "most_cited_domains": [{"domain": d, "queries_cited_in": n, "is_own": d == own}
                                              for d, n in domains.most_common(20)]}
    return {"own_domain": own, "engines": out,
            "note": "AI answers vary between runs; treat shares as samples and re-run on a schedule."}
