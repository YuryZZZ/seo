"""Citation Checker for Local SEO.
Verifies NAP (Name, Address, Phone) consistency across directories and citations.
"""
import re
from dataclasses import dataclass
from typing import List, Dict, Optional
from difflib import SequenceMatcher


@dataclass
class ConsistencyReport:
    """Report on NAP consistency across sources."""
    is_consistent: bool
    variations_found: List[Dict[str, str]]
    recommended_canonical: Dict[str, str]


class CitationChecker:
    """Checker for local citation consistency."""
    
    def __init__(self) -> None:
        """Initialize the citation checker."""
        self.similarity_threshold = 0.85
    
    def check_nap_consistency(
        self,
        business_name: str,
        address: str,
        phone: str,
        sources: List[Dict[str, str]]
    ) -> ConsistencyReport:
        """Check NAP consistency across multiple citation sources.
        
        Args:
            business_name: Canonical business name
            address: Canonical address
            phone: Canonical phone number
            sources: List of citation sources with keys:
                - name: Source name (e.g., "Yelp", "Google")
                - business_name: Name as listed
                - address: Address as listed
                - phone: Phone as listed
                
        Returns:
            ConsistencyReport with analysis results
        """
        variations = []
        normalized_canonical = {
            "name": business_name.strip().lower(),
            "address": address.strip().lower(),
            "phone": self.normalize_phone(phone)
        }
        
        for source in sources:
            source_normalized = {
                "name": source.get("business_name", "").strip().lower(),
                "address": source.get("address", "").strip().lower(),
                "phone": self.normalize_phone(source.get("phone", ""))
            }
            
            inconsistencies = []
            
            # Check name similarity
            name_sim = SequenceMatcher(
                None, 
                normalized_canonical["name"], 
                source_normalized["name"]
            ).ratio()
            if name_sim < self.similarity_threshold:
                inconsistencies.append(f"name mismatch ({name_sim:.2f})")
            
            # Check address similarity
            addr_sim = SequenceMatcher(
                None,
                normalized_canonical["address"],
                source_normalized["address"]
            ).ratio()
            if addr_sim < self.similarity_threshold:
                inconsistencies.append(f"address mismatch ({addr_sim:.2f})")
            
            # Check phone exact match
            if normalized_canonical["phone"] != source_normalized["phone"]:
                inconsistencies.append("phone mismatch")
            
            if inconsistencies:
                variations.append({
                    "source": source.get("name", "Unknown"),
                    "variations": inconsistencies,
                    "source_data": {
                        "business_name": source.get("business_name", ""),
                        "address": source.get("address", ""),
                        "phone": source.get("phone", "")
                    }
                })
        
        is_consistent = len(variations) == 0
        
        return ConsistencyReport(
            is_consistent=is_consistent,
            variations_found=variations,
            recommended_canonical={
                "business_name": business_name,
                "address": address,
                "phone": phone
            }
        )
    
    def find_citations(self, business_name: str) -> List[Dict[str, str]]:
        """Find existing citations for a business across major directories.
        
        Note: This is a mock implementation. In production, this would
        integrate with APIs or scraping tools.
        
        Args:
            business_name: Name of the business to search
            
        Returns:
            List of found citations with source and URL
        """
        # Mock implementation - would integrate with actual directory APIs
        return [
            {
                "source": "Google Business Profile",
                "url": f"https://business.google.com/search?q={business_name.replace(' ', '+')}",
                "status": "found"
            },
            {
                "source": "Yelp",
                "url": f"https://yelp.com/search?find_desc={business_name.replace(' ', '+')}",
                "status": "found"
            },
            {
                "source": "Bing Places",
                "url": f"https://bing.com/places/search?q={business_name.replace(' ', '+')}",
                "status": "found"
            }
        ]
    
    def normalize_phone(self, phone: str) -> str:
        """Normalize phone number to E.164 format.
        
        Args:
            phone: Raw phone number string
            
        Returns:
            Normalized phone number (digits only)
        """
        # Remove all non-digit characters
        digits = re.sub(r'\D', '', phone)
        
        # Handle country code - assume US if 10 digits
        if len(digits) == 10:
            digits = "1" + digits
        
        return digits
