"""SerpApi Google result-page FEATURES for one query: AI Overview (and the domains it cites),
featured snippet, People Also Ask, local pack, knowledge graph, top stories, inline videos,
shopping, and the organic position of an own domain.

VERIFICATION LOG (checked 2026-12-27 against serpapi.com; quotes paraphrased, keys exact):
- AI Overview block, keys `ai_overview`, `text_blocks`, `references`, `page_token`,
  `serpapi_link`, `error`:
    https://serpapi.com/ai-overview
    https://serpapi.com/google-ai-overview-api
  Reference fields `title`, `link`, `snippet`, `source`, `index`. The cited URL is in `link`;
  `source` is a publisher name, not a URL. Text blocks may carry `reference_indexes`.
  Token-only case: the page says it returns `page_token` (and `serpapi_link`) for the request
  when the overview needs a separate fetch. The second request uses engine `google_ai_overview`
  and parameter `page_token`. Both expire within 1 minute, so the second call is made at once.
  Blog, published 2025-09-12, confirms engine/parameter and sequential calls:
    https://serpapi.com/blog/understanding-ai-overview-data-from-serpapi/
  An `ai_overview` holding only `error` ("Can't generate an AI overview right now") is treated
  as NOT present.
  UNVERIFIED: the top-level JSON shape of the `google_ai_overview` engine response. We assume an
  `ai_overview` object with `text_blocks` and `references`; anything else yields no citations.
  UNVERIFIED: whether an overview can also appear with `text_blocks` but without `page_token`
  on the first call. Both shapes are handled.
- Featured snippet / direct answer, key `answer_box` (fields `link`, `title`, `snippet`,
  `displayed_link`, `type`): https://serpapi.com/direct-answer-box-api
  The key was confirmed from the page's JSON examples. Only `link` is used.
- People Also Ask, key `related_questions`, item field `question`:
    https://serpapi.com/google-related-questions-api
  Items with `"type": "ai_overview"` carry `page_token`/`text_blocks` instead of `question`.
  They are skipped as questions, and used as the AI block only if top-level `ai_overview` is absent.
- Local pack, key `local_results` with list `places` (item field `title`):
    https://serpapi.com/search-api (example JSON)
  UNVERIFIED: a bare list under `local_results` is handled defensively; the docs do not show one.
- Knowledge graph `knowledge_graph`, shopping `shopping_results`:
    https://serpapi.com/search-api (example JSON)
- Top stories `top_stories` (items `title`, `link`, `source`): https://serpapi.com/top-stories
- Inline videos `inline_videos` and `inline_video_carousels`:
    https://serpapi.com/inline-videos
- Organic results `organic_results[]` with `position` and `link`: https://serpapi.com/search-api
- NOTE: our fetch of https://serpapi.com/search-api was cut off before its answer_box and
  ai_overview sections. Those keys were confirmed from the sub-pages above instead.
- Not verified: how often Google shows an AI Overview for a given query, country or language.
  A missing `ai_overview` key is reported as "not present in this response", nothing more.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from ..http import request_json
from ..page_audit import domain_of
from .base import Provider

SEARCH_URL = "https://serpapi.com/search.json"


def _truthy(value: Any) -> bool:
    return bool(value)


def _safe_domain_of(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    raw = value.strip()
    if not raw:
        return ""
    try:
        return domain_of(raw)
    except (ValueError, TypeError):
        return ""


def _safe_pos(value: Any, fallback: int) -> int:
    if value is None or isinstance(value, bool):
        return fallback
    if isinstance(value, float) and not math.isfinite(value):
        return fallback
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return fallback


class SerpApiFeatures(Provider):
    name = "serpapi_features"
    kind = "serp_features"
    required_env = ["SERPAPI_KEY"]
    capabilities = ["ai_overview", "featured_snippet", "people_also_ask", "local_pack",
                    "knowledge_graph", "top_stories", "videos", "shopping"]
    notes = ("Third-party SerpApi. Reports Google result-page features and AI Overview citations. "
             "A token-only AI Overview costs a second request.")

    def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        params = dict(params)
        params["api_key"] = self.env("SERPAPI_KEY")
        res = request_json(self.name, "GET", SEARCH_URL, params=params, timeout=60)
        return res if isinstance(res, dict) else {}

    def _ai_block(self, data: dict[str, Any]) -> dict[str, Any] | None:
        block = data.get("ai_overview")
        if isinstance(block, dict) and block:
            return block
        related = data.get("related_questions")
        if isinstance(related, list):
            for item in related:
                if isinstance(item, dict) and item.get("type") == "ai_overview":
                    return item
        return None

    def features(self, query: str, own_domain: str | None = None,
                 country: str = "gb", lang: str = "en") -> dict[str, Any]:
        self.require()
        own = (_safe_domain_of(own_domain) or None) if own_domain else None
        data = self._get({"engine": "google", "q": query, "gl": country.lower(),
                          "hl": lang, "num": 10})

        # AI Overview: inline in the search JSON, or a token exchanged in a second request.
        ai_present = False
        needed_second = False
        cited_urls: list[str] = []
        block = self._ai_block(data)
        if block is not None:
            token = block.get("page_token")
            has_content = bool(block.get("text_blocks") or block.get("references"))
            if has_content or token:
                ai_present = True
            if token and not has_content:
                needed_second = True
                second = self._get({"engine": "google_ai_overview", "page_token": token})
                block = second.get("ai_overview") if isinstance(second.get("ai_overview"), dict) else {}
                # A token alone is not an overview: only content from the follow-up counts.
                ai_present = bool(block.get("text_blocks") or block.get("references"))
        raw_refs = block.get("references") if (ai_present and block) else []
        refs = raw_refs if isinstance(raw_refs, list) else []
        for ref in refs:
            if isinstance(ref, dict) and isinstance(ref.get("link"), str) and ref["link"]:
                if ref["link"] not in cited_urls:
                    cited_urls.append(ref["link"])
        cited_domains: list[str] = []
        for url in cited_urls:
            dom = _safe_domain_of(url)
            if dom and dom not in cited_domains:
                cited_domains.append(dom)
        ai_own = None if own is None else (own in cited_domains)

        # Featured snippet (answer box).
        answer = data.get("answer_box")
        snippet_present = isinstance(answer, dict) and bool(answer)
        raw_snip_url = answer.get("link") if snippet_present else None
        snip_url = raw_snip_url if isinstance(raw_snip_url, str) and raw_snip_url else None
        snip_domain = (_safe_domain_of(snip_url) or None) if snip_url else None
        snip_own = None if own is None else (snip_domain is not None and snip_domain == own)

        # People Also Ask: only real questions (AI-overview items are skipped).
        raw_related = data.get("related_questions")
        questions = [q["question"] for q in (raw_related if isinstance(raw_related, list) else [])
                     if isinstance(q, dict) and q.get("question")]

        # Local pack.
        local = data.get("local_results")
        if isinstance(local, dict):
            raw_places = local.get("places")
            places = raw_places if isinstance(raw_places, list) else []
        elif isinstance(local, list):
            places = local
        else:
            places = []
        places = [p for p in places if isinstance(p, dict)]
        businesses = [p["title"] for p in places if p.get("title")]

        # Organic position of the own domain.
        organic_pos = None
        if own is not None:
            raw_organic = data.get("organic_results")
            for i, row in enumerate(raw_organic if isinstance(raw_organic, list) else [], 1):
                if isinstance(row, dict) and row.get("link") and _safe_domain_of(row["link"]) == own:
                    organic_pos = _safe_pos(row.get("position"), i)
                    break

        present = {
            "ai_overview": ai_present,
            "featured_snippet": snippet_present,
            "people_also_ask": bool(questions),
            "local_pack": bool(places),
            "knowledge_graph": _truthy(data.get("knowledge_graph")),
            "top_stories": _truthy(data.get("top_stories")),
            "videos": _truthy(data.get("inline_videos")) or _truthy(data.get("inline_video_carousels")),
            "shopping": _truthy(data.get("shopping_results")),
        }

        return {
            "query": query,
            "engine": "google",
            "present": present,
            "ai_overview": {
                "present": ai_present,
                "cited_urls": cited_urls,
                "cited_domains": cited_domains,
                "own_cited": ai_own,
                "needed_second_request": needed_second,
            },
            "featured_snippet": {
                "present": snippet_present,
                "url": snip_url,
                "domain": snip_domain,
                "own": snip_own,
            },
            "people_also_ask": questions,
            "local_pack": {"present": bool(places), "businesses": businesses},
            "organic_own_position": organic_pos,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
