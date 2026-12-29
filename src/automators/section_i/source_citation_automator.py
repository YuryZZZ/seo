"""
Source Citation Automator (I4)
Analyzes citation quality and diversity for E-E-A-T quality scoring.
"""

import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from enum import Enum


class CitationType(Enum):
    HIGH_AUTHORITY = "high_authority"
    MEDIUM_AUTHORITY = "medium_authority"
    LOW_AUTHORITY = "low_authority"
    UNVERIFIED = "unverified"


@dataclass
class Citation:
    citation_type: CitationType
    url: str
    domain: str
    is_dofollow: bool = True
    is_contextual: bool = True
    confidence: float = 1.0


@dataclass
class AutomationResult:
    citation_score: float
    unique_domains: int
    total_citations: int
    citations: List[Citation] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class SourceCitationAutomator:
    HIGH_AUTHORITY_DOMAINS = ['.gov', '.edu', 'wikipedia.org', 'nytimes.com', 'bbc.com', 'reuters.com', 'ap.org']
    
    def analyze(self, content: str) -> AutomationResult:
        citations = self.extract_citations(content)
        unique_domains = len(set(c.domain for c in citations))
        total = len(citations)
        score = self.calculate_diversity_score(citations)
        return AutomationResult(
            citation_score=score,
            unique_domains=unique_domains,
            total_citations=total,
            citations=citations
        )
    
    def extract_citations(self, content: str) -> List[Citation]:
        citations = []
        url_pattern = r'https?://[^\s<>"\']+'
        for match in re.finditer(url_pattern, content):
            url = match.group()
            domain = self._extract_domain(url)
            citation_type = self.classify_domain(domain)
            citations.append(Citation(
                citation_type=citation_type,
                url=url,
                domain=domain
            ))
        return citations
    
    def _extract_domain(self, url: str) -> str:
        match = re.search(r'https?://([^/]+)', url)
        return match.group(1) if match else ''
    
    def classify_domain(self, domain: str) -> CitationType:
        domain_lower = domain.lower()
        for auth_domain in self.HIGH_AUTHORITY_DOMAINS:
            if auth_domain in domain_lower:
                return CitationType.HIGH_AUTHORITY
        return CitationType.MEDIUM_AUTHORITY
    
    def calculate_diversity_score(self, citations: List[Citation]) -> float:
        if not citations:
            return 0.0
        unique = len(set(c.domain for c in citations))
        return min((unique / len(citations)) * 100, 100.0)
