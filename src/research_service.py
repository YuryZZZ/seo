"""
SERP & Competitor Research Service for SEO/GEO Framework
Provides SERP data fetching, PAA extraction, and competitor analysis
"""
import os
import re
import json
import time
import logging
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from urllib.parse import urlparse, quote_plus
import hashlib

logger = logging.getLogger(__name__)


@dataclass
class SERPResult:
    """Single SERP result"""
    position: int
    url: str
    title: str
    snippet: str
    domain: str
    is_featured: bool = False
    is_paa: bool = False


@dataclass
class PAAQuestion:
    """People Also Ask question"""
    question: str
    answer: Optional[str] = None
    source_url: Optional[str] = None


@dataclass
class CompetitorData:
    """Competitor page data"""
    url: str
    title: str
    h1: str
    h2_tags: List[str]
    word_count: int
    images: int
    links: int
    schema_types: List[str]
    keywords: List[str]
    content_gaps: List[str]


class CacheManager:
    """Simple file-based cache for research data"""
    
    def __init__(self, cache_dir: str = ".cache/research"):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
    
    def _get_cache_key(self, query: str) -> str:
        return hashlib.md5(query.encode()).hexdigest()
    
    def get(self, query: str, max_age_hours: int = 24) -> Optional[Dict]:
        """Get cached data if not expired"""
        cache_file = os.path.join(self.cache_dir, f"{self._get_cache_key(query)}.json")
        
        if not os.path.exists(cache_file):
            return None
        
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Check age
            cached_time = data.get('timestamp', 0)
            if time.time() - cached_time > max_age_hours * 3600:
                return None
            
            return data.get('data')
        except Exception as e:
            logger.warning(f"Cache read error: {e}")
            return None
    
    def set(self, query: str, data: Dict):
        """Cache data"""
        cache_file = os.path.join(self.cache_dir, f"{self._get_cache_key(query)}.json")
        
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'timestamp': time.time(),
                    'query': query,
                    'data': data
                }, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"Cache write error: {e}")


class ResearchService:
    """
    SERP & Competitor Research Service.
    
    Provides:
    - SERP data fetching (Google Custom Search, Brave Search, or web scraping fallback)
    - People Also Ask extraction
    - Competitor content analysis
    - Content gap identification
    """
    
    def __init__(
        self,
        google_api_key: Optional[str] = None,
        google_cx: Optional[str] = None,
        brave_api_key: Optional[str] = None,
        tavily_api_key: Optional[str] = None,
        perplexity_api_key: Optional[str] = None,
        glm_api_key: Optional[str] = None,
        use_cache: bool = True,
    ):
        """
        Initialize research service.
        
        Args:
            google_api_key: Google API key for Custom Search.
            google_cx: Google Custom Search engine ID.
            brave_api_key: Brave Search API key.
            tavily_api_key: Tavily API key.
            perplexity_api_key: Perplexity API key.
            glm_api_key: GLM API key.
            use_cache: Enable caching of research results
        """
        self.google_api_key = google_api_key or os.getenv("GOOGLE_API_KEY")
        self.google_cx = google_cx or os.getenv("GOOGLE_CX") or os.getenv("GOOGLE_SEARCH_ENGINE_ID")
        self.brave_api_key = brave_api_key or os.getenv("BRAVE_SEARCH_API_KEY")
        self.tavily_api_key = tavily_api_key or os.getenv("TAVILY_API_KEY")
        self.perplexity_api_key = perplexity_api_key or os.getenv("PERPLEXITY_API_KEY")
        self.glm_api_key = glm_api_key or os.getenv("GLM_API_KEY")
        self.cache = CacheManager() if use_cache else None
        self._session = None
        
        logger.info(
            "ResearchService initialized: google=%s brave=%s tavily=%s perplexity=%s glm=%s cache=%s",
            "yes" if (self.google_api_key and self.google_cx) else "no",
            "yes" if self.brave_api_key else "no",
            "yes" if self.tavily_api_key else "no",
            "yes" if self.perplexity_api_key else "no",
            "yes" if self.glm_api_key else "no",
            use_cache,
        )
    
    @property
    def session(self):
        """Lazy load requests session"""
        if self._session is None:
            try:
                import requests
                self._session = requests.Session()
                self._session.headers.update({
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
                })
            except ImportError:
                raise ImportError("requests package required: pip install requests")
        return self._session
    
    def fetch_serp_data(self, query: str, num_results: int = 10, 
                        location: str = "United States") -> List[SERPResult]:
        """
        Fetch SERP data for a query.
        
        Args:
            query: Search query
            num_results: Number of results to fetch
            location: Geographic location for search
            
        Returns:
            List of SERPResult objects
        """
        # Check cache
        cache_key = f"serp:{query}:{num_results}"
        if self.cache:
            cached = self.cache.get(cache_key, max_age_hours=24)
            if cached:
                logger.info(f"Using cached SERP data for: {query}")
                return [SERPResult(**r) for r in cached]
        
        # Try Google Custom Search first.
        if self.google_api_key and self.google_cx:
            try:
                results = self._fetch_google_custom_search(query, num_results)
                if self.cache:
                    self.cache.set(cache_key, [asdict(r) for r in results])
                return results
            except Exception as e:
                logger.warning(f"Google Custom Search failed: {e}, trying Brave/fallback scraping")

        if self.brave_api_key:
            try:
                results = self._fetch_brave_search(query, num_results, location)
                if self.cache:
                    self.cache.set(cache_key, [asdict(r) for r in results])
                return results
            except Exception as e:
                logger.warning(f"Brave Search failed: {e}, falling back to scraping")
        
        # Fallback to web scraping
        try:
            results = self._scrape_serp(query, num_results)
            if self.cache:
                self.cache.set(cache_key, [asdict(r) for r in results])
            return results
        except Exception as e:
            logger.error(f"SERP scraping failed: {e}")
            return []
    
    def _fetch_google_custom_search(self, query: str, num_results: int) -> List[SERPResult]:
        """Fetch SERP data via Google Custom Search API."""
        params = {
            "q": query,
            "key": self.google_api_key,
            "cx": self.google_cx,
            "num": max(1, min(10, num_results)),
        }

        response = self.session.get(
            "https://www.googleapis.com/customsearch/v1",
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        results: List[SERPResult] = []

        for i, item in enumerate(data.get("items", [])[:num_results], 1):
            url = item.get("link", "")
            results.append(
                SERPResult(
                    position=i,
                    url=url,
                    title=item.get("title", ""),
                    snippet=item.get("snippet", ""),
                    domain=self._safe_domain(url),
                    is_featured=False,
                    is_paa=False,
                )
            )

        return results

    @staticmethod
    def _safe_domain(url: Any) -> str:
        """Extract domain safely, rejecting non-strings, control chars, malformed IPv6, and invalid ports."""
        if not isinstance(url, str):
            return ""
        cleaned = url.strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return ""
        try:
            parsed = urlparse(cleaned)
            _ = parsed.port
            return parsed.netloc
        except ValueError:
            return ""

    def _fetch_brave_search(self, query: str, num_results: int, location: str) -> List[SERPResult]:
        """Fetch SERP data via Brave Search API."""
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self.brave_api_key,
        }
        params = {
            "q": query,
            "count": max(1, min(20, num_results)),
            "country": location[:2].upper() if location else "US",
        }

        response = self.session.get(
            "https://api.search.brave.com/res/v1/web/search",
            params=params,
            headers=headers,
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        web = data.get("web", {}) if isinstance(data, dict) else {}
        results: List[SERPResult] = []

        for i, item in enumerate(web.get("results", [])[:num_results], 1):
            url = item.get("url", "")
            results.append(
                SERPResult(
                    position=i,
                    url=url,
                    title=item.get("title", ""),
                    snippet=item.get("description", ""),
                    domain=self._safe_domain(url),
                    is_featured=False,
                    is_paa=False,
                )
            )

        return results
    
    def _scrape_serp(self, query: str, num_results: int) -> List[SERPResult]:
        """Scrape SERP data from Google (fallback)"""
        url = f"https://www.google.com/search?q={quote_plus(query)}&num={num_results}"
        
        response = self.session.get(url, timeout=30)
        response.raise_for_status()
        
        # Simple regex parsing (for fallback only)
        results = []
        
        # Extract title and URL pairs
        title_pattern = r'<h3[^>]*>(.*?)</h3>'
        url_pattern = r'<a href="(/url\?q=([^"]+))"'
        
        titles = re.findall(title_pattern, response.text, re.DOTALL)
        urls = re.findall(url_pattern, response.text)
        
        for i, (title, (_, url)) in enumerate(zip(titles[:num_results], urls[:num_results]), 1):
            # Clean title
            title = re.sub(r'<[^>]+>', '', title).strip()
            
            # Extract snippet (simplified)
            snippet = ""
            
            results.append(SERPResult(
                position=i,
                url=url,
                title=title,
                snippet=snippet,
                domain=self._safe_domain(url),
                is_featured=False,
                is_paa=False
            ))
        
        return results
    
    def extract_paa_questions(self, query: str, max_questions: int = 8) -> List[PAAQuestion]:
        """
        Extract People Also Ask questions for a query.
        
        Args:
            query: Search query
            max_questions: Maximum questions to extract
            
        Returns:
            List of PAAQuestion objects
        """
        cache_key = f"paa:{query}"
        if self.cache:
            cached = self.cache.get(cache_key, max_age_hours=48)
            if cached:
                logger.info(f"Using cached PAA data for: {query}")
                return [PAAQuestion(**q) for q in cached]
        
        questions = []
        
        # Try Tavily for related questions/exploration snippets.
        if self.tavily_api_key:
            try:
                payload = {
                    "api_key": self.tavily_api_key,
                    "query": query,
                    "max_results": max_questions,
                    "search_depth": "basic",
                }
                
                response = self.session.post(
                    "https://api.tavily.com/search",
                    json=payload,
                    timeout=30
                )
                response.raise_for_status()
                
                data = response.json()
                
                for item in data.get("results", [])[:max_questions]:
                    title = item.get("title", "")
                    content = item.get("content", "")
                    candidate_question = title.strip()
                    if candidate_question and not candidate_question.endswith("?"):
                        candidate_question = f"{candidate_question}?"
                    questions.append(PAAQuestion(
                        question=candidate_question or f"What about {query}?",
                        answer=content,
                        source_url=item.get("url", ""),
                    ))
            except Exception as e:
                logger.warning(f"Tavily PAA extraction failed: {e}")
        
        # If no results, generate based on common patterns
        if not questions:
            questions = self._generate_paa_questions(query, max_questions)
        
        if self.cache and questions:
            self.cache.set(cache_key, [asdict(q) for q in questions])
        
        return questions
    
    def _generate_paa_questions(self, query: str, max_questions: int) -> List[PAAQuestion]:
        """Generate PAA-style questions (fallback)"""
        question_starters = [
            "What is",
            "How does",
            "Why is",
            "When should",
            "Where can",
            "What are the benefits of",
            "How to",
            "What are"
        ]
        
        questions = []
        for starter in question_starters[:max_questions]:
            questions.append(PAAQuestion(
                question=f"{starter} {query}?",
                answer=None,
                source_url=None
            ))
        
        return questions
    
    def analyze_competitors(self, urls: List[str], max_per_url: int = 5) -> List[CompetitorData]:
        """
        Analyze competitor pages.
        
        Args:
            urls: List of competitor URLs
            max_per_url: Maximum data points per URL
            
        Returns:
            List of CompetitorData objects
        """
        competitors = []
        
        for url in urls[:10]:  # Limit to 10 URLs
            try:
                data = self._analyze_single_competitor(url)
                if data:
                    competitors.append(data)
                time.sleep(1)  # Rate limiting
            except Exception as e:
                logger.warning(f"Failed to analyze {url}: {e}")
        
        return competitors
    
    def _analyze_single_competitor(self, url: str) -> Optional[CompetitorData]:
        """Analyze a single competitor page"""
        try:
            response = self.session.get(url, timeout=15)
            response.raise_for_status()
            
            html = response.text
            
            # Try BeautifulSoup for parsing
            try:
                from bs4 import BeautifulSoup
                soup = BeautifulSoup(html, 'html.parser')
                
                # Extract title
                title_tag = soup.find('title')
                title = title_tag.get_text().strip() if title_tag else ""
                
                # Extract H1
                h1_tag = soup.find('h1')
                h1 = h1_tag.get_text().strip() if h1_tag else ""
                
                # Extract H2s
                h2_tags = [h.get_text().strip() for h in soup.find_all('h2')[:20]]
                
                # Word count
                text = soup.get_text()
                word_count = len(text.split())
                
                # Images
                images = len(soup.find_all('img'))
                
                # Links
                links = len(soup.find_all('a'))
                
                # Schema types
                schema_types = []
                for script in soup.find_all('script', type='application/ld+json'):
                    try:
                        data = json.loads(script.string)
                        if '@type' in data:
                            schema_types.append(data['@type'])
                    except:
                        pass
                
                # Extract keywords (simplified - look for meta keywords)
                keywords = []
                meta_keywords = soup.find('meta', attrs={'name': 'keywords'})
                if meta_keywords:
                    keywords = [k.strip() for k in meta_keywords.get('content', '').split(',')]
                
                return CompetitorData(
                    url=url,
                    title=title,
                    h1=h1,
                    h2_tags=h2_tags,
                    word_count=word_count,
                    images=images,
                    links=links,
                    schema_types=schema_types,
                    keywords=keywords,
                    content_gaps=[]
                )
                
            except ImportError:
                logger.warning("BeautifulSoup not available, using regex")
                # Fallback to regex
                return self._analyze_with_regex(url, html)
                
        except Exception as e:
            logger.error(f"Error analyzing {url}: {e}")
            return None
    
    def _analyze_with_regex(self, url: str, html: str) -> CompetitorData:
        """Analyze page using regex (fallback)"""
        title = ""
        title_match = re.search(r'<title[^>]*>(.*?)</title>', html, re.DOTALL | re.IGNORECASE)
        if title_match:
            title = title_match.group(1).strip()
        
        h1 = ""
        h1_match = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.DOTALL | re.IGNORECASE)
        if h1_match:
            h1 = re.sub(r'<[^>]+>', '', h1_match.group(1)).strip()
        
        h2_tags = re.findall(r'<h2[^>]*>(.*?)</h2>', html, re.DOTALL | re.IGNORECASE)
        h2_tags = [re.sub(r'<[^>]+>', '', h).strip() for h in h2_tags[:20]]
        
        text = re.sub(r'<[^>]+>', ' ', html)
        word_count = len(text.split())
        
        images = len(re.findall(r'<img', html, re.IGNORECASE))
        links = len(re.findall(r'<a[^>]*href', html, re.IGNORECASE))
        
        return CompetitorData(
            url=url,
            title=title,
            h1=h1,
            h2_tags=h2_tags,
            word_count=word_count,
            images=images,
            links=links,
            schema_types=[],
            keywords=[],
            content_gaps=[]
        )
    
    def identify_content_gaps(self, competitors: List[CompetitorData], 
                              target_keywords: List[str]) -> List[str]:
        """
        Identify content gaps based on competitor analysis.
        
        Args:
            competitors: List of competitor data
            target_keywords: Keywords we want to target
            
        Returns:
            List of content gap opportunities
        """
        gaps = []
        
        # Collect all H2s from competitors
        all_h2s = set()
        for comp in competitors:
            all_h2s.update(comp.h2_tags)
        
        # Find H2s that are questions (good for featured snippets)
        question_h2s = [h for h in all_h2s if '?' in h]
        
        # Find topics covered by multiple competitors
        h2_frequency = {}
        for comp in competitors:
            for h2 in comp.h2_tags:
                h2_lower = h2.lower()
                h2_frequency[h2_lower] = h2_frequency.get(h2_lower, 0) + 1
        
        # Topics covered by 2+ competitors are important
        common_topics = [h for h, count in h2_frequency.items() if count >= 2]
        
        # Identify missing keyword coverage
        covered_keywords = set()
        for comp in competitors:
            covered_keywords.update(k.lower() for k in comp.keywords)
        
        missing_keywords = [k for k in target_keywords 
                          if k.lower() not in covered_keywords]
        
        # Generate gap opportunities
        if question_h2s:
            gaps.append(f"Answer these questions: {', '.join(question_h2s[:5])}")
        
        if common_topics:
            gaps.append(f"Cover common topics: {', '.join(common_topics[:5])}")
        
        if missing_keywords:
            gaps.append(f"Target missing keywords: {', '.join(missing_keywords[:5])}")
        
        # Check for missing schema types
        all_schemas = set()
        for comp in competitors:
            all_schemas.update(comp.schema_types)
        
        recommended_schemas = ['Article', 'FAQPage', 'HowTo']
        missing_schemas = [s for s in recommended_schemas if s not in all_schemas]
        
        if missing_schemas:
            gaps.append(f"Add schema types: {', '.join(missing_schemas)}")
        
        return gaps


# Convenience function
def research_topic(query: str, keywords: List[str] = None) -> Dict[str, Any]:
    """
    Quick research function for a topic.
    
    Args:
        query: Search query
        keywords: Target keywords
        
    Returns:
        Research results dictionary
    """
    service = ResearchService()
    
    serp_results = service.fetch_serp_data(query)
    paa_questions = service.extract_paa_questions(query)
    
    competitor_urls = [r.url for r in serp_results[:5]]
    competitors = service.analyze_competitors(competitor_urls)
    
    gaps = service.identify_content_gaps(competitors, keywords or [])
    
    return {
        'query': query,
        'serp_results': [asdict(r) for r in serp_results],
        'paa_questions': [asdict(q) for q in paa_questions],
        'competitors': [asdict(c) for c in competitors],
        'content_gaps': gaps
    }


if __name__ == "__main__":
    import sys
    
    query = sys.argv[1] if len(sys.argv) > 1 else "AI content marketing"
    
    print(f"Researching: {query}")
    results = research_topic(query)
    
    print(f"\nSERP Results: {len(results['serp_results'])}")
    print(f"PAA Questions: {len(results['paa_questions'])}")
    print(f"Competitors Analyzed: {len(results['competitors'])}")
    print(f"\nContent Gaps:")
    for gap in results['content_gaps']:
        print(f"  - {gap}")
