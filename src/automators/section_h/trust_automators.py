"""Trust flow and citation metrics automators for Section H - Off-Page SEO."""

from ..base_automator import BaseAutomator
from typing import Dict, Any, Optional, List
import logging

logger = logging.getLogger(__name__)


class CitationFlowAutomator(BaseAutomator):
    """Automates citation flow scoring via Majestic API."""
    
    COLUMN_NAME = "citation_flow"
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
    
    def run(self, context: Dict) -> Dict:
        """Fetch citation flow for the site domain."""
        domain = context.get("site_domain", "")
        
        if not domain:
            return {"success": False, "error": "site_domain required", self.COLUMN_NAME: None}
        
        cf = self._fetch_from_majestic(domain) or self._mock_cf(domain)
        rating = self._rate_cf(cf)
        
        return {
            "success": True,
            self.COLUMN_NAME: cf,
            "rating": rating,
            "domain": domain
        }
    
    def _fetch_from_majestic(self, domain: str) -> Optional[int]:
        """Fetch citation flow from Majestic API if client is configured."""
        if self.api_client:
            try:
                return self.api_client.get_citation_flow(domain)
            except Exception as e:
                logger.warning(f"Majestic API error for {domain}: {e}")
        return None
    
    def _mock_cf(self, domain: str) -> int:
        """Generate deterministic mock citation flow (0-100 scale)."""
        base_hash = sum(ord(c) for c in domain) % 50
        return 20 + base_hash
    
    def _rate_cf(self, cf: int) -> str:
        """Rate citation flow score."""
        if cf < 25:
            return "low"
        elif cf < 50:
            return "moderate"
        elif cf < 75:
            return "good"
        return "excellent"


class TrustFlowAutomator(BaseAutomator):
    """Automates trust flow scoring via Majestic API."""
    
    COLUMN_NAME = "trust_flow"
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
    
    def run(self, context: Dict) -> Dict:
        """Fetch trust flow for the site domain."""
        domain = context.get("site_domain", "")
        
        if not domain:
            return {"success": False, "error": "site_domain required", self.COLUMN_NAME: None}
        
        tf = self._fetch_from_majestic(domain) or self._mock_tf(domain)
        
        # Get citation flow for ratio calculation
        cf_context = {"site_domain": domain}
        cf_automator = CitationFlowAutomator(self.api_client)
        cf_result = cf_automator.run(cf_context)
        cf = cf_result.get("citation_flow", 20)
        
        trust_rating = self._rate_trust(tf, cf)
        
        return {
            "success": True,
            self.COLUMN_NAME: tf,
            "citation_flow": cf,
            "trust_ratio": round(tf / cf, 2) if cf > 0 else 0,
            "rating": trust_rating,
            "domain": domain
        }
    
    def _fetch_from_majestic(self, domain: str) -> Optional[int]:
        """Fetch trust flow from Majestic API if client is configured."""
        if self.api_client:
            try:
                return self.api_client.get_trust_flow(domain)
            except Exception as e:
                logger.warning(f"Majestic API error for {domain}: {e}")
        return None
    
    def _mock_tf(self, domain: str) -> int:
        """Generate deterministic mock trust flow (0-100 scale)."""
        base_hash = sum(ord(c) for c in domain) % 40
        return 15 + base_hash
    
    def _rate_trust(self, tf: int, cf: int) -> str:
        """Rate trust flow based on trust-to-citation ratio."""
        ratio = tf / cf if cf > 0 else 0
        if ratio > 0.8:
            return "excellent"
        elif ratio > 0.6:
            return "good"
        elif ratio > 0.4:
            return "average"
        elif ratio > 0.2:
            return "needs_improvement"
        return "poor"


class TopicalTrustFlowAutomator(BaseAutomator):
    """Automates topical trust flow scoring via Majestic API."""
    
    COLUMN_NAME = "topical_trust_flow"
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
    
    def run(self, context: Dict) -> Dict:
        """Fetch topical trust flow categories for the site domain."""
        domain = context.get("site_domain", "")
        
        if not domain:
            return {"success": False, "error": "site_domain required", self.COLUMN_NAME: None}
        
        topics = self._fetch_topics(domain) or self._mock_topics(domain)
        primary_topic = max(topics.items(), key=lambda x: x[1]) if topics else (None, 0)
        
        return {
            "success": True,
            self.COLUMN_NAME: topics,
            "primary_topic": primary_topic[0],
            "primary_score": primary_topic[1],
            "domain": domain
        }
    
    def _fetch_topics(self, domain: str) -> Optional[Dict[str, int]]:
        """Fetch topical trust flow from Majestic API if client is configured."""
        if self.api_client:
            try:
                return self.api_client.get_topical_trust_flow(domain)
            except Exception as e:
                logger.warning(f"Majestic API error for {domain}: {e}")
        return None
    
    def _mock_topics(self, domain: str) -> Dict[str, int]:
        """Generate deterministic mock topical trust flow."""
        domain_hash = sum(ord(c) for c in domain)
        
        # Generate varied topics based on domain hash
        topics = {
            "Business/Industry": 20 + (domain_hash % 30),
            "Computers/Internet": 15 + ((domain_hash >> 1) % 25),
            "Society/People": 10 + ((domain_hash >> 2) % 20),
        }
        
        # Filter out low scores
        return {k: v for k, v in topics.items() if v >= 10}


class BacklinkQualityAutomator(BaseAutomator):
    """Automates backlink quality assessment."""
    
    COLUMN_NAME = "backlink_quality_score"
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
    
    def run(self, context: Dict) -> Dict:
        """Calculate overall backlink quality score."""
        domain = context.get("site_domain", "")
        
        if not domain:
            return {"success": False, "error": "site_domain required", self.COLUMN_NAME: None}
        
        # Gather metrics
        da_result = self._get_domain_authority(domain)
        tf_result = self._get_trust_flow(domain)
        spam_result = self._get_spam_score(domain)
        
        # Calculate composite quality score (0-100)
        quality_score = self._calculate_quality(
            da_result.get("domain_authority", 0),
            tf_result.get("trust_flow", 0),
            spam_result.get("spam_score", 0)
        )
        
        return {
            "success": True,
            self.COLUMN_NAME: quality_score,
            "domain_authority": da_result.get("domain_authority"),
            "trust_flow": tf_result.get("trust_flow"),
            "spam_score": spam_result.get("spam_score"),
            "rating": self._rate_quality(quality_score),
            "domain": domain
        }
    
    def _get_domain_authority(self, domain: str) -> Dict:
        """Get domain authority (mock or API)."""
        from .authority_automators import DomainAuthorityAutomator
        return DomainAuthorityAutomator(self.api_client).run({"site_domain": domain})
    
    def _get_trust_flow(self, domain: str) -> Dict:
        """Get trust flow (mock or API)."""
        return TrustFlowAutomator(self.api_client).run({"site_domain": domain})
    
    def _get_spam_score(self, domain: str) -> Dict:
        """Get spam score (mock or API)."""
        from .authority_automators import SpamScoreAutomator
        return SpamScoreAutomator(self.api_client).run({"site_domain": domain})
    
    def _calculate_quality(self, da: int, tf: int, spam: int) -> int:
        """Calculate composite quality score."""
        # Weighted formula: DA (40%) + TF (40%) - Spam penalty (20%)
        base_score = (da * 0.4) + (tf * 0.4)
        spam_penalty = spam * 2  # 0-20 penalty
        return max(0, min(100, int(base_score - spam_penalty)))
    
    def _rate_quality(self, score: int) -> str:
        """Rate backlink quality score."""
        if score >= 70:
            return "excellent"
        elif score >= 50:
            return "good"
        elif score >= 30:
            return "average"
        elif score >= 15:
            return "poor"
        return "critical"
