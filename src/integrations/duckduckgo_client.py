"""
DuckDuckGo Search Client
Provides real web search results via the ddgs package (no API key required).
Also supports Instant Answer API for definitions/abstracts.
"""
import logging
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

try:
    from ddgs import DDGS
except ImportError:
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        DDGS = None


class DuckDuckGoClient:
    """DuckDuckGo search client using ddgs package for real web search results.

    No API key required. Provides:
    - Full web search results (titles, URLs, snippets)
    - Related suggestions
    - News search
    - Instant answers / definitions (via Instant Answer API)

    Synchronous API — no aiohttp needed.
    """

    def __init__(self):
        """Initialize DuckDuckGo client."""
        self._ddgs = DDGS() if DDGS else None

    async def close(self) -> None:
        """No-op for backward compatibility with async callers."""
        pass

    def search_sync(
        self,
        query: str,
        max_results: int = 10,
        region: str = "uk-en",
    ) -> List[Dict[str, Any]]:
        """Perform a web search and return results.

        Args:
            query: Search query string
            max_results: Maximum number of results to return
            region: Region code for localized results (default: uk-en)

        Returns:
            List of result dicts with title, href, body keys
        """
        if not self._ddgs:
            logger.error("ddgs package not installed. Run: pip install ddgs")
            return []

        try:
            results = list(self._ddgs.text(query, max_results=max_results, region=region))
            logger.info(f"DuckDuckGo search completed: '{query}' -> {len(results)} results")
            return results
        except Exception as e:
            logger.error(f"DuckDuckGo search error: {e}")
            return []

    async def search(
        self,
        query: str,
        max_results: int = 10,
        region: str = "uk-en",
        **kwargs,
    ) -> Dict[str, Any]:
        """Async-compatible search that wraps sync search.

        Returns a dict matching the old API shape for backward compatibility.
        """
        raw_results = self.search_sync(query, max_results=max_results, region=region)

        # Convert to standard format
        organic_results = []
        for idx, r in enumerate(raw_results, 1):
            organic_results.append({
                "position": idx,
                "title": r.get("title", ""),
                "link": r.get("href", ""),
                "snippet": r.get("body", ""),
                "displayed_link": r.get("href", ""),
            })

        return {
            "abstract": "",
            "abstract_text": "",
            "abstract_source": "",
            "abstract_url": "",
            "heading": query,
            "answer": "",
            "related_topics": [],
            "results": organic_results,
            "error": False,
        }

    def search_news(
        self,
        query: str,
        max_results: int = 10,
        region: str = "uk-en",
    ) -> List[Dict[str, Any]]:
        """Search DuckDuckGo news.

        Returns:
            List of news result dicts with title, url, body, date, source keys
        """
        if not self._ddgs:
            return []

        try:
            results = list(self._ddgs.news(query, max_results=max_results, region=region))
            logger.info(f"DuckDuckGo news search: '{query}' -> {len(results)} results")
            return results
        except Exception as e:
            logger.error(f"DuckDuckGo news search error: {e}")
            return []

    def get_suggestions(self, query: str, region: str = "uk-en") -> List[str]:
        """Get related search suggestions by extracting from search results.

        Since ddgs doesn't have a suggestions API, we derive suggestions
        from search result titles and snippets.

        Returns:
            List of suggestion strings
        """
        if not self._ddgs:
            return []

        try:
            # Use a broader search to find related terms
            results = list(self._ddgs.text(f"{query} related", max_results=5, region=region))
            suggestions = []
            for r in results:
                title = r.get("title", "")
                if title and title.lower() != query.lower():
                    suggestions.append(title)
            return suggestions[:10]
        except Exception as e:
            logger.error(f"DuckDuckGo suggestions error: {e}")
            return []

    async def get_related_topics(self, query: str) -> List[Dict[str, str]]:
        """Get related topics via search suggestions.

        Returns list of dicts with text and url keys for backward compatibility.
        """
        suggestions = self.get_suggestions(query)
        related = []
        for suggestion in suggestions:
            related.append({
                "text": suggestion,
                "url": "",
                "category": "",
            })
        return related

    async def get_definition(self, term: str) -> Dict[str, Any]:
        """Get definition for a term via web search.

        Args:
            term: Term to define

        Returns:
            Dict with definition info
        """
        results = self.search_sync(f"define {term}", max_results=3)
        definition = ""
        source = ""
        url = ""

        if results:
            definition = results[0].get("body", "")
            source = results[0].get("title", "")
            url = results[0].get("href", "")

        return {
            "term": term,
            "definition": definition,
            "source": source,
            "url": url,
            "error": not bool(results),
        }

    async def get_abstract(self, topic: str) -> Dict[str, Any]:
        """Get abstract/summary for a topic.

        Args:
            topic: Topic to summarize

        Returns:
            Dict with abstract info
        """
        results = self.search_sync(topic, max_results=3)
        abstract = ""
        source = ""
        url = ""

        if results:
            abstract = results[0].get("body", "")
            source = results[0].get("title", "")
            url = results[0].get("href", "")

        return {
            "topic": topic,
            "abstract": abstract,
            "source": source,
            "url": url,
            "image": "",
            "error": not bool(results),
        }

    async def batch_search(
        self,
        queries: List[str],
        max_concurrent: int = 5,
    ) -> Dict[str, Dict[str, Any]]:
        """Perform multiple searches sequentially (ddgs is synchronous).

        Args:
            queries: List of query strings
            max_concurrent: Ignored (kept for API compatibility)

        Returns:
            Dict mapping queries to their results
        """
        results = {}
        for query in queries:
            results[query] = await self.search(query)
        return results

    def __repr__(self) -> str:
        return f"DuckDuckGoClient(ddgs={'available' if self._ddgs else 'unavailable'})"
