"""
Keyword Research Module for SEO/GEO Framework
Handles keyword discovery, analysis, and competitor gap analysis.
"""

import logging
import math
import os
from typing import Any, Dict, List, Optional, Tuple
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup
import pandas as pd
from urllib.parse import urlparse

try:
    from .apis.brave_search import BraveSearchAPI
    from .apis.glm_search import GLMSearchAPI
    from .apis.google_custom_search import GoogleCustomSearchAPI
    from .apis.perplexity_search import PerplexitySearchAPI
    from .apis.tavily_search import TavilySearchAPI
except ImportError:  # pragma: no cover - fallback for direct script imports
    try:
        from apis.brave_search import BraveSearchAPI
        from apis.glm_search import GLMSearchAPI
        from apis.google_custom_search import GoogleCustomSearchAPI
        from apis.perplexity_search import PerplexitySearchAPI
        from apis.tavily_search import TavilySearchAPI
    except ImportError:  # pragma: no cover
        BraveSearchAPI = None
        GLMSearchAPI = None
        GoogleCustomSearchAPI = None
        PerplexitySearchAPI = None
        TavilySearchAPI = None

logger = logging.getLogger(__name__)

@dataclass
class KeywordData:
    """Data class for keyword information."""
    keyword: str
    search_volume: int
    competition: float  # 0-1 scale
    cpc: float  # Cost per click
    trend: str  # rising, stable, falling
    difficulty: int  # 0-100
    intent: str  # informational, commercial, transactional, navigational
    parent_topic: Optional[str] = None
    related_keywords: List[str] = None
    
    def __post_init__(self):
        if self.related_keywords is None:
            self.related_keywords = []

@dataclass
class CompetitorAnalysis:
    """Data class for competitor analysis."""
    competitor_url: str
    domain_authority: int
    page_authority: int
    backlinks: int
    ranking_keywords: Dict[str, int]  # keyword -> position
    content_gaps: List[str]
    technical_issues: List[str]
    
    def __post_init__(self):
        if self.ranking_keywords is None:
            self.ranking_keywords = {}
        if self.content_gaps is None:
            self.content_gaps = []
        if self.technical_issues is None:
            self.technical_issues = []

class KeywordResearch:
    """Main class for keyword research and analysis."""
    
    def __init__(
        self,
        google_api_key: str = None,
        google_search_engine_id: str = None,
        brave_api_key: str = None,
        tavily_api_key: str = None,
        perplexity_api_key: str = None,
        glm_api_key: str = None,
        enable_live: bool = True,
    ):
        """
        Initialize KeywordResearch with API keys.
        
        Args:
            google_api_key: Google Custom Search API key
            google_search_engine_id: Google Custom Search engine ID
        """
        self.google_api_key = google_api_key or os.getenv("GOOGLE_API_KEY")
        self.google_search_engine_id = (
            google_search_engine_id
            or os.getenv("GOOGLE_SEARCH_ENGINE_ID")
            or os.getenv("GOOGLE_CX")
        )
        self.brave_api_key = brave_api_key or os.getenv("BRAVE_SEARCH_API_KEY")
        self.tavily_api_key = tavily_api_key or os.getenv("TAVILY_API_KEY")
        self.perplexity_api_key = perplexity_api_key or os.getenv("PERPLEXITY_API_KEY")
        self.glm_api_key = glm_api_key or os.getenv("GLM_API_KEY")
        self.enable_live = enable_live
        self.keyword_cache = {}
        self.live_clients = self._init_live_clients()
        self.live_provider_status = {
            "google_custom_search": bool(self.live_clients.get("google_custom_search")),
            "brave_search": bool(self.live_clients.get("brave_search")),
            "tavily_search": bool(self.live_clients.get("tavily_search")),
            "perplexity_search": bool(self.live_clients.get("perplexity_search")),
            "glm_search": bool(self.live_clients.get("glm_search")),
        }
        
    def get_related_keywords(self, seed_keyword: str, max_results: int = 50) -> List[KeywordData]:
        """
        Get related keywords for a seed keyword.
        
        Args:
            seed_keyword: The seed keyword to research
            max_results: Maximum number of related keywords to return
            
        Returns:
            List of KeywordData objects
        """
        logger.info(f"Getting related keywords for: {seed_keyword}")
        
        # Check cache first
        cache_key = f"related_{seed_keyword}_{max_results}"
        if cache_key in self.keyword_cache:
            return self.keyword_cache[cache_key]
        
        keywords = []

        # Baseline synthetic generation.
        related_terms = self._generate_related_terms(seed_keyword)

        # Best-effort live enrichment for terms discovery.
        if self.enable_live:
            live_terms = self._fetch_live_related_terms(seed_keyword, max_results=max_results)
            if live_terms:
                related_terms.extend(live_terms)

        # Deduplicate while preserving order.
        seen = set()
        deduped_terms = []
        for term in related_terms:
            normalized = term.strip().lower()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            deduped_terms.append(term.strip())

        for i, term in enumerate(deduped_terms[:max_results]):
            keyword_data = KeywordData(
                keyword=term,
                search_volume=max(100, 10000 // (i + 1)),
                competition=min(0.9, 0.1 + (i * 0.05)),
                cpc=0.5 + (i * 0.1),
                trend="stable",
                difficulty=min(95, 20 + (i * 5)),
                intent=self._determine_intent(term),
                parent_topic=seed_keyword,
                related_keywords=[]
            )

            # Best-effort live enrichment for metrics (capped for runtime safety).
            if self.enable_live and i < 10:
                self._enrich_keyword_metrics_from_live(keyword_data)

            keywords.append(keyword_data)
        
        self.keyword_cache[cache_key] = keywords
        return keywords

    def _init_live_clients(self) -> Dict[str, object]:
        clients: Dict[str, object] = {}
        if not self.enable_live:
            return clients

        if self.google_api_key and self.google_search_engine_id and GoogleCustomSearchAPI is not None:
            try:
                clients["google_custom_search"] = GoogleCustomSearchAPI(
                    api_key=self.google_api_key,
                    search_engine_id=self.google_search_engine_id,
                )
            except Exception as e:
                logger.warning("Failed to initialize GoogleCustomSearchAPI client: %s", e)

        if self.brave_api_key and BraveSearchAPI is not None:
            try:
                clients["brave_search"] = BraveSearchAPI(self.brave_api_key)
            except Exception as e:
                logger.warning("Failed to initialize BraveSearch client: %s", e)

        if self.tavily_api_key and TavilySearchAPI is not None:
            try:
                clients["tavily_search"] = TavilySearchAPI(self.tavily_api_key)
            except Exception as e:
                logger.warning("Failed to initialize TavilySearch client: %s", e)

        if self.perplexity_api_key and PerplexitySearchAPI is not None:
            try:
                clients["perplexity_search"] = PerplexitySearchAPI(self.perplexity_api_key)
            except Exception as e:
                logger.warning("Failed to initialize PerplexitySearch client: %s", e)

        if self.glm_api_key and GLMSearchAPI is not None:
            try:
                clients["glm_search"] = GLMSearchAPI(self.glm_api_key)
            except Exception as e:
                logger.warning("Failed to initialize GLMSearch client: %s", e)

        return clients

    def _fetch_live_related_terms(self, seed_keyword: str, max_results: int) -> List[str]:
        terms: List[str] = []
        google_client = self.live_clients.get("google_custom_search")
        brave_client = self.live_clients.get("brave_search")
        tavily_client = self.live_clients.get("tavily_search")
        perplexity_client = self.live_clients.get("perplexity_search")
        glm_client = self.live_clients.get("glm_search")

        if google_client:
            try:
                response = google_client.search(seed_keyword, num=5)
                data = response.get("data", {}) if isinstance(response, dict) else {}
                for item in data.get("items", []):
                    title = item.get("title")
                    snippet = item.get("snippet")
                    if title:
                        terms.append(title)
                    if snippet:
                        terms.append(snippet)
            except Exception as e:
                logger.warning("Google Custom Search keyword discovery failed: %s", e)

        if brave_client:
            try:
                response = brave_client.search_web(seed_keyword, count=5)
                data = response.get("data", {}) if isinstance(response, dict) else {}
                web_data = data.get("web", {}) if isinstance(data, dict) else {}
                for item in web_data.get("results", []):
                    title = item.get("title")
                    snippet = item.get("description")
                    if title:
                        terms.append(title)
                    if snippet:
                        terms.append(snippet)
            except Exception as e:
                logger.warning("Brave Search keyword discovery failed: %s", e)

        if tavily_client:
            try:
                response = tavily_client.search(seed_keyword, max_results=5)
                data = response.get("data", {}) if isinstance(response, dict) else {}
                for item in data.get("results", []):
                    title = item.get("title")
                    content = item.get("content")
                    if title:
                        terms.append(title)
                    if content:
                        terms.append(content)
            except Exception as e:
                logger.warning("Tavily keyword discovery failed: %s", e)

        if perplexity_client:
            try:
                response = perplexity_client.search(
                    query=f"List concise related searches for: {seed_keyword}"
                )
                data = response.get("data", {}) if isinstance(response, dict) else {}
                content = self._extract_chat_content(data)
                if content:
                    terms.extend(line.strip("- ") for line in content.splitlines() if line.strip())
            except Exception as e:
                logger.warning("Perplexity keyword discovery failed: %s", e)

        if glm_client:
            try:
                response = glm_client.search(query=f"Related search terms: {seed_keyword}")
                data = response.get("data", {}) if isinstance(response, dict) else {}
                content = self._extract_chat_content(data)
                if content:
                    terms.extend(line.strip("- ") for line in content.splitlines() if line.strip())
            except Exception as e:
                logger.warning("GLM keyword discovery failed: %s", e)

        return terms[:max_results]

    def _enrich_keyword_metrics_from_live(self, keyword_data: KeywordData) -> None:
        keyword = keyword_data.keyword

        google_client = self.live_clients.get("google_custom_search")
        if google_client:
            try:
                meta = google_client.get_search_metadata(keyword)
                total_results = self._safe_int(meta.get("total_results"), 0)
                if total_results > 0:
                    keyword_data.search_volume = max(
                        keyword_data.search_volume,
                        int(math.log10(total_results + 1) * 3500),
                    )
                    keyword_data.competition = min(
                        1.0,
                        max(keyword_data.competition, math.log10(total_results + 1) / 10.0),
                    )
                    keyword_data.difficulty = max(
                        keyword_data.difficulty,
                        min(100, int(keyword_data.competition * 100)),
                    )
            except Exception as e:
                logger.debug("Google Custom Search enrichment failed for %s: %s", keyword, e)

        brave_client = self.live_clients.get("brave_search")
        if brave_client:
            try:
                res = brave_client.search_web(keyword, count=5)
                data = res.get("data", {}) if isinstance(res, dict) else {}
                web_data = data.get("web", {}) if isinstance(data, dict) else {}
                result_count = len(web_data.get("results", []))
                if result_count > 0:
                    keyword_data.competition = min(1.0, max(keyword_data.competition, result_count / 20.0))
                    keyword_data.difficulty = max(
                        keyword_data.difficulty,
                        min(100, int(keyword_data.competition * 100)),
                    )
            except Exception as e:
                logger.debug("Brave enrichment failed for %s: %s", keyword, e)

    def _extract_chat_content(self, payload: Dict[str, Any]) -> str:
        if not isinstance(payload, dict):
            return ""
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            return ""
        first = choices[0] if isinstance(choices[0], dict) else {}
        message = first.get("message", {}) if isinstance(first, dict) else {}
        content = message.get("content", "") if isinstance(message, dict) else ""
        return str(content or "")

    def _safe_int(self, value: object, default: int) -> int:
        try:
            return int(float(str(value)))
        except Exception:
            return default

    def _safe_float(self, value: object, default: float) -> float:
        try:
            return float(str(value))
        except Exception:
            return default
    
    def analyze_competitor(self, url: str, target_keywords: List[str] = None) -> CompetitorAnalysis:
        """
        Analyze a competitor website.
        
        Args:
            url: Competitor website URL
            target_keywords: List of keywords to check rankings for
            
        Returns:
            CompetitorAnalysis object
        """
        logger.info(f"Analyzing competitor: {url}")
        
        try:
            # Fetch competitor page
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Extract basic information
            title = soup.title.string if soup.title else "No title"
            meta_desc = soup.find('meta', attrs={'name': 'description'})
            meta_desc = meta_desc['content'] if meta_desc else "No description"
            
            # Simulate competitor analysis
            # In real implementation, would use SEO APIs
            analysis = CompetitorAnalysis(
                competitor_url=url,
                domain_authority=45,  # Simulated
                page_authority=35,    # Simulated
                backlinks=1200,       # Simulated
                ranking_keywords=self._simulate_rankings(target_keywords or []),
                content_gaps=self._identify_content_gaps(soup, target_keywords or []),
                technical_issues=self._check_technical_issues(soup, response)
            )
            
            return analysis
            
        except Exception as e:
            logger.error(f"Error analyzing competitor {url}: {e}")
            # Return minimal analysis on error
            return CompetitorAnalysis(
                competitor_url=url,
                domain_authority=0,
                page_authority=0,
                backlinks=0,
                ranking_keywords={},
                content_gaps=["Failed to analyze"],
                technical_issues=[f"Analysis error: {str(e)}"]
            )
    
    def find_content_gaps(self, 
                         target_url: str, 
                         competitor_urls: List[str],
                         keywords: List[str]) -> Dict[str, List[str]]:
        """
        Find content gaps between target and competitors.
        
        Args:
            target_url: Your website URL
            competitor_urls: List of competitor URLs
            keywords: Keywords to analyze
            
        Returns:
            Dictionary with gap analysis
        """
        logger.info(f"Finding content gaps for {target_url} vs {len(competitor_urls)} competitors")
        
        gaps = {
            "missing_keywords": [],
            "weak_positions": [],
            "opportunity_keywords": [],
            "technical_gaps": []
        }
        
        # Analyze target site
        target_analysis = self.analyze_competitor(target_url, keywords)
        
        # Analyze competitors
        competitor_analyses = []
        for comp_url in competitor_urls:
            analysis = self.analyze_competitor(comp_url, keywords)
            competitor_analyses.append(analysis)
        
        # Find keywords competitors rank for but target doesn't
        all_competitor_keywords = set()
        for analysis in competitor_analyses:
            all_competitor_keywords.update(analysis.ranking_keywords.keys())
        
        target_keywords = set(target_analysis.ranking_keywords.keys())
        gaps["missing_keywords"] = list(all_competitor_keywords - target_keywords)
        
        # Find keywords where target has weak positions
        for keyword, position in target_analysis.ranking_keywords.items():
            if position > 20:  # Beyond page 2
                gaps["weak_positions"].append({
                    "keyword": keyword,
                    "position": position,
                    "suggestion": "Improve content and backlinks"
                })
        
        # Find opportunity keywords (low competition, good volume)
        for keyword in keywords:
            related = self.get_related_keywords(keyword, 10)
            for kw_data in related:
                if (kw_data.difficulty < 40 and 
                    kw_data.search_volume > 500 and
                    kw_data.keyword not in target_keywords):
                    gaps["opportunity_keywords"].append({
                        "keyword": kw_data.keyword,
                        "volume": kw_data.search_volume,
                        "difficulty": kw_data.difficulty,
                        "intent": kw_data.intent
                    })
        
        # Collect technical issues
        gaps["technical_gaps"] = target_analysis.technical_issues
        
        return gaps
    
    def export_keyword_data(self, keywords: List[KeywordData], format: str = "csv") -> str:
        """
        Export keyword data to specified format.
        
        Args:
            keywords: List of KeywordData objects
            format: Export format (csv, json, excel)
            
        Returns:
            File path of exported data
        """
        if not keywords:
            return ""
        
        # Convert to dictionaries
        data = [asdict(kw) for kw in keywords]
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        if format.lower() == "json":
            filename = f"keywords_{timestamp}.json"
            with open(filename, 'w') as f:
                json.dump(data, f, indent=2)
                
        elif format.lower() == "excel":
            filename = f"keywords_{timestamp}.xlsx"
            df = pd.DataFrame(data)
            df.to_excel(filename, index=False)
            
        else:  # csv default
            filename = f"keywords_{timestamp}.csv"
            df = pd.DataFrame(data)
            df.to_csv(filename, index=False)
        
        logger.info(f"Exported {len(keywords)} keywords to {filename}")
        return filename
    
    def _generate_related_terms(self, keyword: str) -> List[str]:
        """Generate related terms for a keyword."""
        # This is a simplified version
        # In production, would use keyword research APIs
        current_year = datetime.now(timezone.utc).year
        related = []
        
        # Add variations
        related.append(f"{keyword} {current_year}")
        related.append(f"best {keyword}")
        related.append(f"{keyword} guide")
        related.append(f"how to {keyword}")
        related.append(f"{keyword} tips")
        
        # Add question variations
        related.append(f"what is {keyword}")
        related.append(f"how does {keyword} work")
        related.append(f"why is {keyword} important")
        
        return related
    
    def _determine_intent(self, keyword: str) -> str:
        """Determine search intent from keyword."""
        keyword_lower = keyword.lower()
        
        if any(word in keyword_lower for word in ['buy', 'price', 'cost', 'deal', 'discount']):
            return 'transactional'
        elif any(word in keyword_lower for word in ['best', 'review', 'compare', 'top']):
            return 'commercial'
        elif any(word in keyword_lower for word in ['how to', 'what is', 'why', 'guide', 'tutorial']):
            return 'informational'
        elif any(word in keyword_lower for word in ['.com', 'website', 'login']):
            return 'navigational'
        else:
            return 'informational'
    
    def _simulate_rankings(self, keywords: List[str]) -> Dict[str, int]:
        """Simulate keyword rankings for demonstration."""
        rankings = {}
        for i, keyword in enumerate(keywords):
            # Simulate ranking position
            position = (i % 50) + 1  # 1-50
            rankings[keyword] = position
        return rankings
    
    def _identify_content_gaps(self, soup: BeautifulSoup, keywords: List[str]) -> List[str]:
        """Identify content gaps on a page."""
        gaps = []
        
        # Get page text
        text = soup.get_text().lower()
        
        # Check for keywords in content
        for keyword in keywords:
            keyword_lower = keyword.lower()
            if keyword_lower not in text:
                gaps.append(f"Missing keyword: {keyword}")
        
        # Check for common content elements
        if len(soup.find_all(['h1', 'h2', 'h3'])) < 3:
            gaps.append("Insufficient heading structure")
        
        if len(text.split()) < 300:
            gaps.append("Content too thin (less than 300 words)")
        
        return gaps
    
    def _check_technical_issues(self, soup: BeautifulSoup, response) -> List[str]:
        """Check for technical SEO issues."""
        issues = []
        
        # Check response
        if response.status_code != 200:
            issues.append(f"HTTP status {response.status_code}")
        
        # Check title
        title = soup.title
        if not title or not title.string or len(title.string.strip()) < 10:
            issues.append("Missing or short title tag")
        
        # Check meta description
        meta_desc = soup.find('meta', attrs={'name': 'description'})
        if not meta_desc or not meta_desc.get('content'):
            issues.append("Missing meta description")
        elif len(meta_desc['content']) < 50:
            issues.append("Meta description too short")
        
        # Check for H1
        h1_tags = soup.find_all('h1')
        if len(h1_tags) == 0:
            issues.append("No H1 tag found")
        elif len(h1_tags) > 1:
            issues.append(f"Multiple H1 tags found: {len(h1_tags)}")
        
        return issues

# Example usage
if __name__ == "__main__":
    # Initialize keyword research
    kr = KeywordResearch()
    
    # Get related keywords
    keywords = kr.get_related_keywords("SEO tools", 10)
    print(f"Found {len(keywords)} related keywords:")
    for kw in keywords[:5]:
        print(f"  - {kw.keyword}: Volume={kw.search_volume}, Difficulty={kw.difficulty}")
    
    # Analyze competitor
    analysis = kr.analyze_competitor("https://example.com", ["SEO", "marketing"])
    print(f"\nCompetitor analysis for {analysis.competitor_url}:")
    print(f"  Domain Authority: {analysis.domain_authority}")
    print(f"  Content gaps: {len(analysis.content_gaps)}")
    
    # Export data
    export_file = kr.export_keyword_data(keywords, "csv")
    print(f"\nExported to: {export_file}")
