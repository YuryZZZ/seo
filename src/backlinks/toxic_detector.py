"""Toxic Backlink Detector for SEO/GEO Framework.
Identifies spammy, low-quality, and potentially harmful backlinks.
"""

import re
from dataclasses import dataclass
from typing import List, Dict, Optional, Set
from urllib.parse import urlparse

try:
    import tldextract
    HAS_TLDEXTRACT = True
except ImportError:
    HAS_TLDEXTRACT = False


@dataclass
class ToxicityScore:
    """Represents the toxicity analysis of a backlink."""
    url: str
    spam_score: float  # 0-100
    penguin_risk: str  # low/medium/high
    anchor_overoptimization: bool
    irrelevant_source: bool
    overall_toxicity: float
    
    def is_toxic(self, threshold: float = 70.0) -> bool:
        """Determine if link is toxic based on overall score."""
        return self.overall_toxicity >= threshold
    
    def to_dict(self) -> Dict:
        """Convert to dictionary representation."""
        return {
            "url": self.url,
            "spam_score": self.spam_score,
            "penguin_risk": self.penguin_risk,
            "anchor_overoptimization": self.anchor_overoptimization,
            "irrelevant_source": self.irrelevant_source,
            "overall_toxicity": self.overall_toxicity,
            "is_toxic": self.is_toxic()
        }


class ToxicLinkDetector:
    """Detects toxic backlinks using multiple spam indicators."""
    
    # Known spam TLDs
    SPAM_TLDS: Set[str] = {
        "tk", "ml", "ga", "cf", "gq", "top", "xyz", "click", "link",
        "work", "date", "party", "racing", "win", "bid", "download"
    }
    
    # Suspicious keywords in domain
    SPAM_KEYWORDS: Set[str] = {
        "porn", "xxx", "sex", "casino", "poker", "viagra", "cialis",
        "loan", "payday", "credit", "debt", "weight", "diet", "pill"
    }
    
    # Penguin risk thresholds
    PENGUIN_LOW = 30.0
    PENGUIN_MEDIUM = 60.0
    PENGUIN_HIGH = 80.0
    
    def __init__(self, brand_keywords: Optional[List[str]] = None):
        """Initialize detector with brand keywords for anchor analysis.
        
        Args:
            brand_keywords: List of brand-related keywords for natural anchor detection
        """
        self.brand_keywords = set(brand_keywords or [])
        self._spam_patterns = self._compile_spam_patterns()
    
    def _compile_spam_patterns(self) -> List[re.Pattern]:
        """Compile regex patterns for spam detection."""
        patterns = [
            r"\b\d{5,}\b",  # Long number strings
            r"[a-zA-Z]{20,}",  # Very long word strings
            r"^[a-z]{1,3}\d{5,}$",  # Short letters + many numbers
        ]
        return [re.compile(p, re.IGNORECASE) for p in patterns]
    
    def _extract_domain(self, url: str) -> str:
        """Extract domain from URL."""
        if not url:
            return ""
        
        try:
            parsed = urlparse(url if "://" in url else f"http://{url}")
            if HAS_TLDEXTRACT:
                ext = tldextract.extract(parsed.netloc)
                return f"{ext.domain}.{ext.suffix}" if ext.suffix else ext.domain
            return parsed.netloc.lower()
        except Exception:
            return ""
    
    def _check_spam_indicators(self, domain: str) -> float:
        """Calculate spam indicator score (0-100).
        
        Args:
            domain: Domain name to analyze
            
        Returns:
            Spam score from 0-100
        """
        if not domain:
            return 100.0
        
        score = 0.0
        domain_lower = domain.lower()
        
        # Check spam TLD
        if HAS_TLDEXTRACT:
            ext = tldextract.extract(domain)
            if ext.suffix.lower() in self.SPAM_TLDS:
                score += 30.0
        
        # Check for numeric domains (common in spam)
        if re.search(r"\d{4,}", domain_lower):
            score += 25.0
        
        # Check for excessive hyphens
        hyphen_count = domain_lower.count("-")
        if hyphen_count >= 3:
            score += 20.0
        elif hyphen_count == 2:
            score += 10.0
        
        # Check for spam keywords in domain
        for keyword in self.SPAM_KEYWORDS:
            if keyword in domain_lower:
                score += 35.0
                break
        
        # Check domain length (very long domains suspicious)
        if len(domain) > 50:
            score += 15.0
        
        return min(score, 100.0)
    
    def _check_anchor_ratio(self, anchor: str) -> bool:
        """Check if anchor text shows over-optimization patterns.
        
        Args:
            anchor: Anchor text to analyze
            
        Returns:
            True if over-optimized, False otherwise
        """
        if not anchor:
            return False
        
        anchor_lower = anchor.lower()
        
        # Check for exact match money keywords (long, keyword-stuffed)
        words = anchor_lower.split()
        if len(words) > 6:
            # Long anchors are suspicious
            return True
        
        # Check for commercial intent keywords
        money_keywords = [
            "buy", "cheap", "discount", "free", "best price", "order",
            "click here", "read more", "learn more", "visit website"
        ]
        
        for kw in money_keywords:
            if kw in anchor_lower:
                return True
        
        # Check for exact match brand keywords without variation
        if anchor_lower in self.brand_keywords:
            # Exact brand match is okay, but check frequency elsewhere
            return False
        
        # Check for patterns suggesting spam
        for pattern in self._spam_patterns:
            if pattern.search(anchor):
                return True
        
        return False
    
    def _check_relevance(self, source_domain: str, target_hints: Optional[List[str]] = None) -> bool:
        """Check if source domain appears irrelevant.
        
        Args:
            source_domain: Source domain of the link
            target_hints: Optional hints about target content topic
            
        Returns:
            True if likely irrelevant, False otherwise
        """
        if not target_hints:
            return False
        
        domain_lower = source_domain.lower()
        
        # Simple relevance check - in real implementation would use
        # more sophisticated content analysis or categorization
        for hint in target_hints:
            if hint.lower() in domain_lower:
                return False
        
        # If no overlap found, might be irrelevant
        # This is a simplified check
        return True
    
    def _calculate_penguin_risk(self, spam_score: float, 
                                anchor_optimized: bool,
                                irrelevant: bool) -> str:
        """Calculate Penguin algorithm risk level.
        
        Args:
            spam_score: Spam indicator score (0-100)
            anchor_optimized: Whether anchor is over-optimized
            irrelevant: Whether source appears irrelevant
            
        Returns:
            Risk level: "low", "medium", or "high"
        """
        risk_factors = 0
        
        if spam_score >= self.PENGUIN_MEDIUM:
            risk_factors += 2
        elif spam_score >= self.PENGUIN_LOW:
            risk_factors += 1
        
        if anchor_optimized:
            risk_factors += 1
        
        if irrelevant:
            risk_factors += 1
        
        if risk_factors >= 3 or spam_score >= self.PENGUIN_HIGH:
            return "high"
        elif risk_factors >= 2:
            return "medium"
        
        return "low"
    
    def analyze_link(self, url: str, anchor: str, 
                     source_domain: str,
                     target_hints: Optional[List[str]] = None) -> ToxicityScore:
        """Analyze a single backlink for toxicity.
        
        Args:
            url: Full URL of the backlink
            anchor: Anchor text used
            source_domain: Domain providing the link
            target_hints: Optional topic hints for relevance check
            
        Returns:
            ToxicityScore with analysis results
        """
        # Extract domain from URL if source_domain not provided
        if not source_domain and url:
            source_domain = self._extract_domain(url)
        
        # Calculate individual scores
        spam_score = self._check_spam_indicators(source_domain)
        anchor_overoptimized = self._check_anchor_ratio(anchor)
        irrelevant = self._check_relevance(source_domain, target_hints)
        
        # Calculate overall toxicity
        overall = spam_score * 0.6  # Spam score is 60% weight
        
        if anchor_overoptimized:
            overall += 20.0
        
        if irrelevant:
            overall += 15.0
        
        overall = min(overall, 100.0)
        
        # Determine Penguin risk
        penguin_risk = self._calculate_penguin_risk(
            spam_score, anchor_overoptimized, irrelevant
        )
        
        return ToxicityScore(
            url=url,
            spam_score=spam_score,
            penguin_risk=penguin_risk,
            anchor_overoptimization=anchor_overoptimized,
            irrelevant_source=irrelevant,
            overall_toxicity=round(overall, 2)
        )
    
    def batch_analyze(self, links: List[Dict]) -> List[ToxicityScore]:
        """Analyze multiple backlinks in batch.
        
        Args:
            links: List of dicts with keys: url, anchor, source_domain, target_hints
            
        Returns:
            List of ToxicityScore results
        """
        results = []
        
        for link in links:
            try:
                score = self.analyze_link(
                    url=link.get("url", ""),
                    anchor=link.get("anchor", ""),
                    source_domain=link.get("source_domain", ""),
                    target_hints=link.get("target_hints")
                )
                results.append(score)
            except Exception:
                # Return maximum toxicity on error
                results.append(ToxicityScore(
                    url=link.get("url", ""),
                    spam_score=100.0,
                    penguin_risk="high",
                    anchor_overoptimization=True,
                    irrelevant_source=True,
                    overall_toxicity=100.0
                ))
        
        return results
    
    def get_toxic_links(self, links: List[Dict], 
                        threshold: float = 70.0) -> List[ToxicityScore]:
        """Filter and return only toxic links.
        
        Args:
            links: List of link dictionaries
            threshold: Toxicity threshold (default 70)
            
        Returns:
            List of toxic links exceeding threshold
        """
        all_scores = self.batch_analyze(links)
        return [s for s in all_scores if s.is_toxic(threshold)]
    
    def generate_disavow_list(self, toxic_links: List[ToxicityScore],
                              include_domain: bool = True) -> str:
        """Generate Google disavow file content.
        
        Args:
            toxic_links: List of toxic links to disavow
            include_domain: Whether to include domain-level disavow
            
        Returns:
            Formatted disavow file content
        """
        lines = []
        
        for score in toxic_links:
            if include_domain and score.spam_score > 80:
                # High spam domains get domain-level disavow
                domain = self._extract_domain(score.url)
                domain_line = f"domain:{domain}"
                if domain_line not in lines:
                    lines.append(domain_line)
            else:
                lines.append(score.url)
        
        return "\n".join(lines)
