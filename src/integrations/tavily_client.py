"""
Tavily API Client
Free tier web search API for SEO research.
Rate limits: 1000 requests/month on free tier.
"""
import aiohttp
from typing import Dict, List, Optional, Any
import logging

logger = logging.getLogger(__name__)


class TavilyClient:
    """Free tier Tavily API client for web search.
    
    Tavily provides AI-optimized search results ideal for:
    - Competitor research
    - Content gap analysis
    - Trending topic discovery
    
    Free tier: 1000 requests/month
    Docs: https://docs.tavily.com/
    """
    
    BASE_URL = "https://api.tavily.com"
    
    def __init__(self, api_key: Optional[str] = None):
        """Initialize Tavily client.
        
        Args:
            api_key: Tavily API key. If None, uses environment variable
                     TAVILY_API_KEY or free tier with limitations.
        """
        self.api_key = api_key
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def close(self) -> None:
        """Close the aiohttp session."""
        if self._session and not self._session.closed:
            await self._session.close()
    
    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
        include_domains: Optional[List[str]] = None,
        exclude_domains: Optional[List[str]] = None,
        include_answer: bool = False,
        include_raw_content: bool = False
    ) -> Dict[str, Any]:
        """Perform a web search using Tavily API.
        
        Args:
            query: Search query string
            max_results: Maximum number of results (1-10)
            search_depth: "basic" or "advanced" (advanced uses more credits)
            include_domains: Only include results from these domains
            exclude_domains: Exclude results from these domains
            include_answer: Include AI-generated answer
            include_raw_content: Include raw HTML content
            
        Returns:
            Dict with search results including:
            - results: List of search result dicts
            - answer: AI-generated answer (if include_answer=True)
            - query: Original query
        """
        session = await self._get_session()
        
        payload = {
            "api_key": self.api_key,
            "query": query,
            "max_results": min(max_results, 10),
            "search_depth": search_depth,
            "include_answer": include_answer,
            "include_raw_content": include_raw_content
        }
        
        if include_domains:
            payload["include_domains"] = include_domains
        if exclude_domains:
            payload["exclude_domains"] = exclude_domains
        
        try:
            async with session.post(
                f"{self.BASE_URL}/search",
                json=payload,
                headers={"Content-Type": "application/json"}
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    logger.info(f"Tavily search completed: {query}")
                    return data
                else:
                    error_text = await response.text()
                    logger.error(f"Tavily API error {response.status}: {error_text}")
                    return {
                        "error": True,
                        "status_code": response.status,
                        "message": error_text,
                        "results": []
                    }
        except aiohttp.ClientError as e:
            logger.error(f"Tavily connection error: {e}")
            return {"error": True, "message": str(e), "results": []}
    
    async def extract(
        self,
        urls: List[str],
        extract_depth: str = "basic"
    ) -> Dict[str, Any]:
        """Extract content from URLs.
        
        Args:
            urls: List of URLs to extract content from
            extract_depth: "basic" or "advanced"
            
        Returns:
            Dict with extracted content from each URL
        """
        session = await self._get_session()
        
        payload = {
            "api_key": self.api_key,
            "urls": urls,
            "extract_depth": extract_depth
        }
        
        try:
            async with session.post(
                f"{self.BASE_URL}/extract",
                json=payload
            ) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    error_text = await response.text()
                    logger.error(f"Tavily extract error: {error_text}")
                    return {"error": True, "message": error_text}
        except aiohttp.ClientError as e:
            logger.error(f"Tavily connection error: {e}")
            return {"error": True, "message": str(e)}
    
    async def crawl(
        self,
        url: str,
        max_depth: int = 1,
        max_breadth: int = 20,
        limit: int = 50,
        query: Optional[str] = None
    ) -> Dict[str, Any]:
        """Crawl a website starting from URL.
        
        Args:
            url: Starting URL
            max_depth: Maximum crawl depth
            max_breadth: Maximum links per page
            limit: Maximum pages to crawl
            query: Optional query to guide crawling
            
        Returns:
            Dict with crawled content
        """
        session = await self._get_session()
        
        payload = {
            "api_key": self.api_key,
            "url": url,
            "max_depth": max_depth,
            "max_breadth": max_breadth,
            "limit": limit
        }
        
        if query:
            payload["query"] = query
        
        try:
            async with session.post(
                f"{self.BASE_URL}/crawl",
                json=payload
            ) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    error_text = await response.text()
                    logger.error(f"Tavily crawl error: {error_text}")
                    return {"error": True, "message": error_text}
        except aiohttp.ClientError as e:
            logger.error(f"Tavily connection error: {e}")
            return {"error": True, "message": str(e)}
    
    def __repr__(self) -> str:
        return f"TavilyClient(api_key={'***' if self.api_key else 'None'})"
