"""Which provider serves which engine, and an honest status for each."""
from __future__ import annotations

from typing import Any

from .errors import NotConfigured, NotSupported, ProviderError
from .models import SerpResponse
from .providers.ai_answers import PerplexitySonar
from .providers.ai_gemini import GeminiGrounded
from .providers.ai_openai import OpenAIWebSearch
from .providers.authority import OpenPageRank
from .providers.backlinks import DataForSeoBacklinks
from .providers.keyword_volume import DataForSeoKeywords, GoogleAdsKeywordPlanner, KeywordsEverywhere
from .providers.bing import BingWebmaster, IndexNow
from .providers.google_public import ChromeUXReport, KnowledgeGraph, PageSpeedInsights
from .providers.gsc import GoogleSearchConsole
from .providers.serp_features import SerpApiFeatures
from .providers.serp import BraveSearch, DuckDuckGoInstantAnswer, SerpApi, Serper

ENGINES = ["google", "bing", "duckduckgo", "brave", "yahoo", "yandex", "baidu", "naver"]

UNAVAILABLE = [
    {"name": "google_custom_search", "reason": "Discontinued by Google on 1 January 2027; closed to new customers."},
    {"name": "bing_web_search_api", "reason": "Retired by Microsoft in August 2025."},
    {"name": "bing_ai_performance", "reason": "Dashboard only; Microsoft has not released an API."},
    {"name": "duckduckgo_results_api", "reason": "Does not exist. Only the Instant Answer API is official."},
    {"name": "google_trends_api", "reason": "Alpha, approved testers only. Add when access is granted."},
    {"name": "copilot_citation_tracking", "reason": "Microsoft offers no API for Copilot citations; Bing AI Performance is dashboard only."},
]


class Registry:
    def __init__(self) -> None:
        self.gsc = GoogleSearchConsole()
        self.psi = PageSpeedInsights()
        self.crux = ChromeUXReport()
        self.kg = KnowledgeGraph()
        self.bing = BingWebmaster()
        self.indexnow = IndexNow()
        self.brave = BraveSearch()
        self.serper = Serper()
        self.serpapi = SerpApi()
        self.ddg = DuckDuckGoInstantAnswer()
        self.opr = OpenPageRank()
        self.perplexity = PerplexitySonar()
        self.openai = OpenAIWebSearch()
        self.gemini = GeminiGrounded()
        self.backlinks = DataForSeoBacklinks()
        self.features = SerpApiFeatures()
        self.ads_keywords = GoogleAdsKeywordPlanner()
        self.dfs_keywords = DataForSeoKeywords()
        self.ke_keywords = KeywordsEverywhere()

    def all(self) -> list[Any]:
        return [self.gsc, self.bing, self.serper, self.serpapi, self.brave, self.ddg,
                self.psi, self.crux, self.kg, self.opr, self.indexnow, self.perplexity, self.openai, self.gemini,
                self.ads_keywords, self.ke_keywords, self.dfs_keywords, self.backlinks, self.features]

    def volume_provider(self):
        """First configured search-volume source, or None. Google's planner, then Keywords Everywhere, then DataForSEO."""
        for prov in (self.ads_keywords, self.ke_keywords, self.dfs_keywords):
            if prov.is_configured():
                return prov
        return None

    def answer_engines(self) -> list[Any]:
        return [self.perplexity, self.openai, self.gemini]

    def status(self) -> dict[str, Any]:
        providers = [p.status().to_dict() for p in self.all()]
        covered = {e: self._route(e) is not None for e in ENGINES}
        return {"providers": providers, "engine_coverage": covered, "unavailable": UNAVAILABLE}

    def _route(self, engine: str):
        """Return a callable(query, count, country, lang) or None when nothing is configured."""
        if engine == "brave":
            return self.brave.search if self.brave.is_configured() else None
        if engine == "google" and self.serper.is_configured():
            return self.serper.search
        if engine in SerpApi.QUERY_PARAM and self.serpapi.is_configured():
            return lambda q, count, country, lang: self.serpapi.search(q, engine, count, country, lang)
        return None

    def serp(self, query: str, engine: str, count: int = 10, country: str = "gb", lang: str = "en") -> SerpResponse:
        if engine != "brave" and engine not in SerpApi.QUERY_PARAM:
            return SerpResponse(engine, "none", query, status="not_supported",
                                detail=f"engine '{engine}' is not supported")
        route = self._route(engine)
        if route is None:
            need = {"brave": "BRAVE_SEARCH_API_KEY", "google": "SERPER_API_KEY or SERPAPI_KEY"}.get(engine, "SERPAPI_KEY")
            return SerpResponse(engine, "none", query, status="not_configured", detail=f"set {need}")
        try:
            return route(query, count, country, lang)
        except NotConfigured as exc:
            return SerpResponse(engine, exc.provider, query, status="not_configured", detail=str(exc))
        except NotSupported as exc:
            return SerpResponse(engine, "none", query, status="not_supported", detail=str(exc))
        except ProviderError as exc:
            return SerpResponse(engine, exc.provider, query, status="error", detail=str(exc))

    def serp_multi(self, query: str, engines: list[str], **kw: Any) -> list[SerpResponse]:
        return [self.serp(query, e, **kw) for e in engines]
