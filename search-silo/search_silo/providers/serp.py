"""Search-result providers: Brave (own index), Serper (Google), SerpApi (many engines),
DuckDuckGo Instant Answer (official, but not a results API)."""
from __future__ import annotations

import math
from typing import Any

from ..errors import NotSupported, ProviderError
from ..http import redact, request_json
from ..models import SerpItem, SerpResponse
from .base import Provider


def _pos(value: Any, default: int) -> int:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


class BraveSearch(Provider):
    name = "brave"
    required_env = ["BRAVE_SEARCH_API_KEY"]
    capabilities = ["serp:brave"]
    notes = "Brave's own independent index. Prepaid, metered billing."

    def search(self, query: str, count: int = 10, country: str = "GB", lang: str = "en") -> SerpResponse:
        self.require()
        safe_count = max(1, min(_pos(count, 10), 20))
        data = request_json(self.name, "GET", "https://api.search.brave.com/res/v1/web/search",
                            params={"q": query, "count": safe_count, "country": country, "search_lang": lang},
                            headers={"X-Subscription-Token": self.env("BRAVE_SEARCH_API_KEY")})
        if not isinstance(data, dict):
            raise ProviderError(self.name, 200, "unexpected response shape")
        web = data.get("web")
        raw_results = web.get("results") if isinstance(web, dict) else []
        results = raw_results if isinstance(raw_results, list) else []
        items = [
            SerpItem(i, str(r.get("title") or ""), str(r.get("url") or ""), str(r.get("description") or ""))
            for i, r in enumerate(results, 1)
            if isinstance(r, dict)
        ]
        return SerpResponse("brave", self.name, query, items=items)


class Serper(Provider):
    name = "serper"
    required_env = ["SERPER_API_KEY"]
    capabilities = ["serp:google"]
    notes = "Third-party Google results. Replaces the Custom Search JSON API (ends 1 Jan 2027)."

    def search(self, query: str, count: int = 10, country: str = "gb", lang: str = "en") -> SerpResponse:
        self.require()
        data = request_json(self.name, "POST", "https://google.serper.dev/search",
                            headers={"X-API-KEY": self.env("SERPER_API_KEY")},
                            json_body={"q": query, "gl": country.lower(), "hl": lang, "num": count})
        if not isinstance(data, dict):
            raise ProviderError(self.name, 200, "unexpected response shape")
        err = data.get("error") or data.get("message")
        organic = data.get("organic")
        if err and not organic:
            raise ProviderError(self.name, 200, redact(str(err)))
        organic_list = organic if isinstance(organic, list) else []
        items = [
            SerpItem(
                _pos(r.get("position"), i),
                r.get("title") or "",
                r.get("link") or "",
                r.get("snippet") or "",
            )
            for i, r in enumerate(organic_list, 1)
            if isinstance(r, dict)
        ]
        raw_paa = data.get("peopleAlsoAsk")
        raw_related = data.get("relatedSearches")
        extras = {
            "people_also_ask": [
                p.get("question")
                for p in (raw_paa if isinstance(raw_paa, list) else [])
                if isinstance(p, dict) and p.get("question")
            ],
            "related_searches": [
                p.get("query")
                for p in (raw_related if isinstance(raw_related, list) else [])
                if isinstance(p, dict) and p.get("query")
            ],
        }
        return SerpResponse("google", self.name, query, items=items, extras=extras)


class SerpApi(Provider):
    name = "serpapi"
    required_env = ["SERPAPI_KEY"]
    QUERY_PARAM = {"google": "q", "bing": "q", "duckduckgo": "q", "yahoo": "p",
                   "yandex": "text", "baidu": "q", "naver": "query"}
    capabilities = [f"serp:{e}" for e in QUERY_PARAM]
    notes = "Third-party. The only route here to Bing, DuckDuckGo, Yahoo, Yandex, Baidu and Naver results."

    def search(self, query: str, engine: str = "google", count: int = 10,
               country: str = "gb", lang: str = "en") -> SerpResponse:
        self.require()
        if engine not in self.QUERY_PARAM:
            raise NotSupported(f"serpapi engine '{engine}' is not mapped")
        safe_count = max(0, _pos(count, 10))
        params: dict[str, Any] = {"engine": engine, self.QUERY_PARAM[engine]: query,
                                  "api_key": self.env("SERPAPI_KEY")}
        if engine == "google":
            params.update({"gl": country.lower(), "hl": lang, "num": safe_count})
        elif engine == "bing":
            params.update({"cc": country.upper(), "count": safe_count})
        elif engine == "duckduckgo":
            params.update({"kl": f"{country.lower()}-{lang}"})
        data = request_json(self.name, "GET", "https://serpapi.com/search.json", params=params, timeout=60)
        if not isinstance(data, dict):
            raise ProviderError(self.name, 200, "unexpected response shape")
        organic = data.get("organic_results")
        if data.get("error") and not organic:
            if "hasn't returned any results" in str(data["error"]):
                return SerpResponse(engine, self.name, query, items=[], detail="no results for this query")
            raise ProviderError(self.name, 200, redact(str(data["error"])))
        organic_list = organic if isinstance(organic, list) else []
        items = [
            SerpItem(
                _pos(r.get("position"), i),
                r.get("title") or "",
                r.get("link") or "",
                r.get("snippet") or "",
            )
            for i, r in enumerate(organic_list[:safe_count], 1)
            if isinstance(r, dict)
        ]
        raw_rq = data.get("related_questions")
        raw_rs = data.get("related_searches")
        extras = {
            "people_also_ask": [
                p.get("question")
                for p in (raw_rq if isinstance(raw_rq, list) else [])
                if isinstance(p, dict) and p.get("question")
            ],
            "related_searches": [
                p.get("query")
                for p in (raw_rs if isinstance(raw_rs, list) else [])
                if isinstance(p, dict) and p.get("query")
            ],
        }
        return SerpResponse(engine, self.name, query, items=items, extras=extras)


class DuckDuckGoInstantAnswer(Provider):
    name = "duckduckgo_instant_answer"
    kind = "entity"
    capabilities = ["instant_answer"]
    notes = ("DuckDuckGo's only official API. Keyless. Returns abstracts and related topics, "
             "not ranked web results; use serpapi engine=duckduckgo for those.")

    def answer(self, query: str) -> dict[str, Any]:
        data = request_json(self.name, "GET", "https://api.duckduckgo.com/",
                            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1})
        if not isinstance(data, dict):
            return {"heading": None, "abstract": None, "abstract_source": None,
                    "abstract_url": None, "answer": None, "definition": None, "related_topics": []}
        raw_topics = data.get("RelatedTopics")
        topics = raw_topics if isinstance(raw_topics, list) else []
        return {"heading": data.get("Heading"), "abstract": data.get("AbstractText"),
                "abstract_source": data.get("AbstractSource"), "abstract_url": data.get("AbstractURL"),
                "answer": data.get("Answer"), "definition": data.get("Definition"),
                "related_topics": [t.get("Text") for t in topics if isinstance(t, dict) and t.get("Text")][:10]}
