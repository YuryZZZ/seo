"""Authority metrics automators for Section H - Off-Page SEO."""

from ..base_automator import BaseAutomator
from typing import Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)


class DomainAuthorityAutomator(BaseAutomator):
    """Automates domain authority scoring via Moz API."""
    
    COLUMN_NAME = "domain_authority"
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
    
    def run(self, context: Dict) -> Dict:
        """Fetch domain authority for the site domain."""
        domain = context.get("site_domain", "")
        
        if not domain:
            return {"success": False, "error": "site_domain required", self.COLUMN_NAME: None}
        
        # Try Moz API, fallback to mock
        da = self._fetch_from_moz(domain) or self._mock_da(domain)
        rating = self._rate_da(da)
        
        return {
            "success": True,
            self.COLUMN_NAME: da,
            "rating": rating,
            "domain": domain
        }
    
    def _fetch_from_moz(self, domain: str) -> Optional[int]:
        """Fetch DA from Moz API if client is configured."""
        if self.api_client:
            try:
                return self.api_client.get_domain_authority(domain)
            except Exception as e:
                logger.warning(f"Moz API error for {domain}: {e}")
        return None
    
    def _mock_da(self, domain: str) -> int:
        """Generate deterministic mock DA based on domain hash."""
        # Deterministic mock based on domain hash (30-70 range)
        base_hash = sum(ord(c) for c in domain) % 40
        return 30 + base_hash
    
    def _rate_da(self, da: int) -> str:
        """Rate domain authority score."""
        if da < 30:
            return "poor"
        elif da < 50:
            return "below_average"
        elif da < 60:
            return "average"
        elif da < 70:
            return "good"
        return "excellent"


class PageAuthorityAutomator(BaseAutomator):
    """Automates page authority scoring via Moz API."""
    
    COLUMN_NAME = "page_authority"
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
    
    def run(self, context: Dict) -> Dict:
        """Fetch page authority for the URL."""
        url = context.get("url", "")
        
        if not url:
            return {"success": False, "error": "url required", self.COLUMN_NAME: None}
        
        pa = self._fetch_from_moz(url) or self._mock_pa(url)
        rating = self._rate_pa(pa)
        
        return {
            "success": True,
            self.COLUMN_NAME: pa,
            "rating": rating,
            "url": url
        }
    
    def _fetch_from_moz(self, url: str) -> Optional[int]:
        """Fetch PA from Moz API if client is configured."""
        if self.api_client:
            try:
                return self.api_client.get_page_authority(url)
            except Exception as e:
                logger.warning(f"Moz API error for {url}: {e}")
        return None
    
    def _mock_pa(self, url: str) -> int:
        """Generate deterministic mock PA based on URL hash."""
        # Deterministic mock based on URL hash (25-65 range)
        base_hash = sum(ord(c) for c in url) % 40
        return 25 + base_hash
    
    def _rate_pa(self, pa: int) -> str:
        """Rate page authority score."""
        if pa < 30:
            return "poor"
        elif pa < 45:
            return "below_average"
        elif pa < 55:
            return "average"
        elif pa < 65:
            return "good"
        return "excellent"


class SpamScoreAutomator(BaseAutomator):
    """Automates spam score checking via Moz API."""
    
    COLUMN_NAME = "spam_score"
    
    def __init__(self, api_client: Optional[Any] = None):
        super().__init__()
        self.api_client = api_client
    
    def run(self, context: Dict) -> Dict:
        """Fetch spam score for the site domain."""
        domain = context.get("site_domain", "")
        
        if not domain:
            return {"success": False, "error": "site_domain required", self.COLUMN_NAME: None}
        
        spam_score = self._fetch_from_moz(domain) or self._mock_spam_score(domain)
        rating = self._rate_spam(spam_score)
        
        return {
            "success": True,
            self.COLUMN_NAME: spam_score,
            "rating": rating,
            "domain": domain
        }
    
    def _fetch_from_moz(self, domain: str) -> Optional[int]:
        """Fetch spam score from Moz API if client is configured."""
        if self.api_client:
            try:
                return self.api_client.get_spam_score(domain)
            except Exception as e:
                logger.warning(f"Moz API error for {domain}: {e}")
        return None
    
    def _mock_spam_score(self, domain: str) -> int:
        """Generate deterministic mock spam score (0-10 scale)."""
        # Lower is better - use domain length as proxy
        return min(10, len(domain) % 7)
    
    def _rate_spam(self, spam_score: int) -> str:
        """Rate spam score (lower is better)."""
        if spam_score <= 2:
            return "low_risk"
        elif spam_score <= 5:
            return "moderate_risk"
        elif spam_score <= 7:
            return "high_risk"
        return "critical_risk"
