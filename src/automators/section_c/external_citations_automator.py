"""
External Citations Automator (C7)
Finds authoritative sources for content claims.
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
import re
from urllib.parse import urlparse

from duckduckgo_search import DDGS

from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class CitationSource:
    """Represents a suggested citation source."""
    url: str
    title: str
    domain: str
    authority_score: int  # 0-100 based on domain type
    relevance_score: int  # 0-100 based on topic match
    snippet: str = ""


class ExternalCitationsAutomator(BaseAutomator):
    """
    C7: External Citations / Source Finding
    
    Identifies claims needing citation and finds authoritative
    sources to support them, prioritizing .gov and .edu domains.
    """
    
    # High-authority domain patterns
    HIGH_AUTHORITY_DOMAINS = {
        ".gov": 100,
        ".edu": 90,
        ".org": 70,
        ".ac.uk": 95,
        ".gov.uk": 95,
        ".nih.gov": 100,
        ".who.int": 100,
        ".cdc.gov": 100,
        ".mayo.org": 85,
        ".harvard.edu": 95,
        ".stanford.edu": 95,
        ".mit.edu": 95
    }
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.max_sources_per_claim = self.config.get("max_sources_per_claim", 3)
        self.min_claim_length = self.config.get("min_claim_length", 20)
    
    def _extract_claims(self, content: str) -> List[str]:
        """Extract statements that likely need citation."""
        claims = []
        
        # Remove HTML
        content = re.sub(r'<[^>]+>', '', content)
        
        # Split into sentences
        sentences = re.split(r'[.!?]+', content)
        
        # Patterns that indicate claims needing citation
        claim_patterns = [
            r'\b(?:studies?|research|data|statistics?|report|survey)\s+(?:show|indicate|suggest|reveal|found)',
            r'\baccording to\b',
            r'\b(?:experts?|scientists?|researchers?|doctors?)\s+(?:say|believe|found|recommend)',
            r'\b\d+(?:\.\d+)?%?\s+(?:of|people|users|companies)',
            r'\b(?:increased?|decreased?|rose|fell|grew|dropped)\s+(?:by|to)\s+\d+',
            r'\b(?:found that|shows that|indicates that|proves that)',
            r'\bsource:\s*\w',
            r'\b(?:published|reported|stated)\s+(?:in|by|that)'
        ]
        
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) < self.min_claim_length:
                continue
            
            for pattern in claim_patterns:
                if re.search(pattern, sentence, re.IGNORECASE):
                    claims.append(sentence)
                    break
        
        return claims[:15]  # Limit claims
    
    def _get_domain_authority(self, url: str) -> int:
        """Calculate authority score based on domain."""
        try:
            parsed = urlparse(url)
            domain = parsed.netloc.lower()
        except Exception:
            return 50
        
        # Check high-authority patterns
        for pattern, score in self.HIGH_AUTHORITY_DOMAINS.items():
            if domain.endswith(pattern):
                return score
        
        # Default authority
        return 50
    
    def _search_sources(self, query: str, max_results: int = 10) -> List[CitationSource]:
        """Search for authoritative sources on a topic."""
        sources = []
        
        try:
            with DDGS() as ddgs:
                results = ddgs.text(query, max_results=max_results)
                
                for r in results:
                    url = r.get("href", "")
                    if not url:
                        continue
                    
                    domain = urlparse(url).netloc
                    authority = self._get_domain_authority(url)
                    
                    source = CitationSource(
                        url=url,
                        title=r.get("title", ""),
                        domain=domain,
                        authority_score=authority,
                        relevance_score=70,  # Base relevance from search
                        snippet=r.get("body", "")[:200]
                    )
                    sources.append(source)
        
        except Exception as e:
            self.logger.warning(f"Source search failed: {e}")
        
        # Sort by combined score
        sources.sort(key=lambda s: s.authority_score + s.relevance_score, reverse=True)
        
        return sources
    
    def _extract_existing_citations(self, content: str) -> List[str]:
        """Extract existing citation URLs from content."""
        # Find URLs in content
        url_pattern = r'https?://[^\s<>"\']+(?:\.[^\s<>"\']+)*/?[^\s<>"\']?'
        urls = re.findall(url_pattern, content)
        
        # Also find citation-style references
        citation_patterns = [
            r'\[?\d+\]?\s*[:.]?\s*(https?://[^\s]+)',
            r'source:\s*(https?://[^\s]+)',
            r'via\s+(https?://[^\s]+)'
        ]
        
        for pattern in citation_patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            urls.extend(matches)
        
        return list(set(urls))
    
    def _calculate_citation_quality(
        self, 
        existing_citations: List[str]
    ) -> int:
        """Calculate quality score for existing citations."""
        if not existing_citations:
            return 0
        
        total_score = 0
        for url in existing_citations:
            total_score += self._get_domain_authority(url)
        
        return min(100, total_score // len(existing_citations) + 20)
    
    def analyze(
        self,
        content: str,
        topic: str,
        existing_citations: Optional[List[str]] = None
    ) -> AutomatorResult:
        """
        Analyze content for citation needs and find sources.
        
        Args:
            content: The content to analyze
            topic: The main topic/keyword
            existing_citations: Optional list of already-cited URLs
        
        Returns:
            AutomatorResult with citation analysis
        """
        self.logger.info(f"Analyzing citations for topic: {topic}")
        
        # Get claims needing citation
        claims_needing_citation = self._extract_claims(content)
        
        # Get existing citations
        if existing_citations is None:
            existing_citations = self._extract_existing_citations(content)
        
        # Find sources for each claim
        suggested_sources = []
        
        for claim in claims_needing_citation[:5]:  # Limit for performance
            # Extract key terms from claim
            claim_words = re.findall(r'\b[a-z]{4,}\b', claim.lower())
            query = f"{topic} {' '.join(claim_words[:5])}"
            
            sources = self._search_sources(query, max_results=5)
            
            # Filter out already-cited sources
            existing_urls = set(existing_citations)
            new_sources = [s for s in sources if s.url not in existing_urls]
            
            for source in new_sources[:self.max_sources_per_claim]:
                suggested_sources.append({
                    "url": source.url,
                    "title": source.title,
                    "domain": source.domain,
                    "authority_score": source.authority_score,
                    "for_claim": claim[:100] + "..." if len(claim) > 100 else claim
                })
        
        # Sort by authority
        suggested_sources.sort(key=lambda s: s["authority_score"], reverse=True)
        
        # Calculate citation quality
        citation_quality_score = self._calculate_citation_quality(existing_citations)
        
        result_data = {
            "claims_needing_citation": claims_needing_citation,
            "suggested_sources": suggested_sources[:15],
            "existing_citations_count": len(existing_citations),
            "citation_quality_score": citation_quality_score
        }
        
        return AutomatorResult(
            success=True,
            data=result_data,
            metadata={
                "topic": topic,
                "claims_found": len(claims_needing_citation),
                "sources_suggested": len(suggested_sources)
            }
        )
