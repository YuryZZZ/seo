"""Backlink Quality Scorer for SEO/GEO Framework.

Calculates quality scores for individual backlinks and profiles.
"""

from typing import Dict, List, Optional
from .analyzer import Backlink, LinkType


class BacklinkQualityScorer:
    """Calculates quality scores for backlinks."""
    
    @staticmethod
    def calculate_domain_score(domain_authority: float, page_authority: float) -> float:
        """Calculate normalized domain authority score (0-1)."""
        da = domain_authority or 0
        pa = page_authority or 0
        return (da * 0.6 + pa * 0.4) / 100
    
    @staticmethod
    def calculate_anchor_score(anchor_text: str, target_keyword: str) -> float:
        """Score anchor text relevance (0-1)."""
        if not anchor_text:
            return 0.0
        anchor_lower = anchor_text.lower()
        if target_keyword and target_keyword.lower() in anchor_lower:
            return 1.0
        words = anchor_lower.split()
        if len(words) <= 3:
            return 0.8
        return 0.5
    
    @staticmethod
    def calculate_link_score(backlink: Backlink, target_keyword: str = "") -> float:
        """Calculate overall link quality score (0-1)."""
        domain_score = BacklinkQualityScorer.calculate_domain_score(
            backlink.domain_authority or 0,
            backlink.page_authority or 0
        )
        anchor_score = BacklinkQualityScorer.calculate_anchor_score(
            backlink.anchor_text,
            target_keyword
        )
        type_multiplier = 1.0 if backlink.link_type == LinkType.DOFOLLOW else 0.0
        
        return domain_score * 0.5 + anchor_score * 0.3 + type_multiplier * 0.2
    
    @staticmethod
    def calculate_profile_score(backlinks: List[Backlink], target_keyword: str = "") -> Dict[str, float]:
        """Calculate aggregate profile quality metrics."""
        if not backlinks:
            return {
                'total': 0,
                'avg_score': 0.0,
                'dofollow_ratio': 0.0,
                'unique_domains': 0
            }
        
        scores = [BacklinkQualityScorer.calculate_link_score(b, target_keyword) for b in backlinks]
        dofollow = len([b for b in backlinks if b.link_type == LinkType.DOFOLLOW])
        unique_domains = len(set(b.source_url.split('/')[2] for b in backlinks))
        
        return {
            'total': len(backlinks),
            'avg_score': sum(scores) / len(scores),
            'dofollow_ratio': dofollow / len(backlinks),
            'unique_domains': unique_domains
        }
    
    @staticmethod
    def calculate_toxicity_score(backlink: Backlink) -> float:
        """Calculate toxicity risk score (0-1, higher = more toxic)."""
        score = 0.0
        
        # Low domain authority is suspicious
        if backlink.domain_authority is not None and backlink.domain_authority < 10:
            score += 0.3
        
        # Exact match anchors can be spammy
        if backlink.anchor_text and len(backlink.anchor_text.split()) <= 2:
            score += 0.2
        
        # Suspicious TLDs
        suspicious_tlds = ['.xyz', '.click', '.link', '.top']
        source_lower = backlink.source_url.lower()
        for tld in suspicious_tlds:
            if tld in source_lower:
                score += 0.5
                break
        
        return min(score, 1.0)
    
    @staticmethod
    def identify_high_quality(backlinks: List[Backlink], threshold: float = 0.7) -> List[Backlink]:
        """Filter backlinks above quality threshold."""
        return [
            b for b in backlinks 
            if BacklinkQualityScorer.calculate_link_score(b) >= threshold
        ]
    
    @staticmethod
    def identify_toxic(backlinks: List[Backlink], threshold: float = 0.5) -> List[Backlink]:
        """Identify potentially toxic backlinks."""
        return [
            b for b in backlinks 
            if BacklinkQualityScorer.calculate_toxicity_score(b) >= threshold
        ]
