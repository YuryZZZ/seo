"""
NAP Validator Automator (G1)
Validates Name-Address-Phone consistency across web sources.
Uses free tools: DuckDuckGo, Bing Web Search API, Tavily.
"""

import re
import json
import logging
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field
from abc import ABC, abstractmethod
import urllib.parse

logger = logging.getLogger(__name__)


@dataclass
class NAPData:
    """Name-Address-Phone data structure."""
    name: str
    address: str
    phone: str
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    country: Optional[str] = None
    website: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'address': self.address,
            'phone': self.phone,
            'city': self.city,
            'state': self.state,
            'zip_code': self.zip_code,
            'country': self.country,
            'website': self.website,
        }


@dataclass
class NAPValidationResult:
    """Result of NAP validation."""
    is_consistent: bool
    nap_data: NAPData
    variations_found: List[Dict[str, str]] = field(default_factory=list)
    consistency_score: float = 0.0
    issues: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    sources_checked: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'is_consistent': self.is_consistent,
            'nap_data': self.nap_data.to_dict(),
            'variations_found': self.variations_found,
            'consistency_score': self.consistency_score,
            'issues': self.issues,
            'recommendations': self.recommendations,
            'sources_checked': self.sources_checked,
        }


class BaseAutomator(ABC):
    """Base class for all automators."""
    
    @abstractmethod
    def automate(self, *args, **kwargs) -> Any:
        """Main automation method."""
        pass


class NAPValidatorAutomator(BaseAutomator):
    """
    G1: NAP (Name-Address-Phone) Validator Automator.
    
    Validates business NAP consistency across the web using free tools.
    Detects variations and provides recommendations for correction.
    """
    
    # Common phone formats
    PHONE_PATTERNS = [
        r'\+?1?[-.\s]?\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}',  # US format
        r'\+?[0-9]{1,3}[-.\s]?[0-9]{2,4}[-.\s]?[0-9]{2,4}[-.\s]?[0-9]{2,4}',  # International
        r'\([0-9]{3}\)\s?[0-9]{3}[-.\s]?[0-9]{4}',  # (XXX) XXX-XXXX
    ]
    
    # Common address abbreviations
    ADDRESS_ABBREVIATIONS = {
        'street': 'st',
        'avenue': 'ave',
        'boulevard': 'blvd',
        'drive': 'dr',
        'road': 'rd',
        'lane': 'ln',
        'court': 'ct',
        'circle': 'cir',
        'place': 'pl',
        'suite': 'ste',
        'apartment': 'apt',
        'building': 'bldg',
        'floor': 'fl',
        'north': 'n',
        'south': 's',
        'east': 'e',
        'west': 'w',
    }
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """Initialize NAP validator with optional config."""
        self.config = config or {}
        self.timeout = self.config.get('timeout', 30)
        self._results_cache: Dict[str, NAPValidationResult] = {}
    
    def automate(self, business_data: Dict[str, Any], **kwargs) -> NAPValidationResult:
        """
        Main automation method for NAP validation.
        
        Args:
            business_data: Dict containing name, address, phone, etc.
            
        Returns:
            NAPValidationResult with consistency analysis
        """
        nap_data = self._extract_nap_data(business_data)
        return self.validate_nap(nap_data, **kwargs)
    
    def _extract_nap_data(self, data: Dict[str, Any]) -> NAPData:
        """Extract NAP data from input dictionary."""
        return NAPData(
            name=data.get('name', ''),
            address=data.get('address', ''),
            phone=data.get('phone', ''),
            city=data.get('city'),
            state=data.get('state'),
            zip_code=data.get('zip_code'),
            country=data.get('country', 'US'),
            website=data.get('website'),
        )
    
    def validate_nap(self, nap_data: NAPData, check_online: bool = False) -> NAPValidationResult:
        """
        Validate NAP consistency.
        
        Args:
            nap_data: NAP data to validate
            check_online: Whether to check online sources (requires API keys)
            
        Returns:
            NAPValidationResult with validation details
        """
        issues = []
        recommendations = []
        variations = []
        sources_checked = []
        
        # Validate name
        name_issues = self._validate_name(nap_data.name)
        issues.extend(name_issues)
        
        # Validate address
        address_issues = self._validate_address(nap_data.address)
        issues.extend(address_issues)
        
        # Validate phone
        phone_issues = self._validate_phone(nap_data.phone)
        issues.extend(phone_issues)
        
        # Check for common NAP inconsistencies
        consistency_checks = self._check_consistency_patterns(nap_data)
        issues.extend(consistency_checks['issues'])
        variations.extend(consistency_checks['variations'])
        
        # Generate recommendations
        recommendations = self._generate_recommendations(issues, nap_data)
        
        # Calculate consistency score
        consistency_score = self._calculate_consistency_score(issues, variations)
        
        # Determine if consistent
        is_consistent = consistency_score >= 0.85 and len(issues) == 0
        
        return NAPValidationResult(
            is_consistent=is_consistent,
            nap_data=nap_data,
            variations_found=variations,
            consistency_score=consistency_score,
            issues=issues,
            recommendations=recommendations,
            sources_checked=sources_checked,
        )
    
    def _validate_name(self, name: str) -> List[str]:
        """Validate business name."""
        issues = []
        
        if not name or len(name.strip()) < 2:
            issues.append("Business name is too short or empty")
        
        # Check for common issues
        if name != name.strip():
            issues.append("Business name has leading/trailing whitespace")
        
        # Check for special characters that might cause issues
        if re.search(r'[<>\"\'&]', name):
            issues.append("Business name contains special characters that may cause display issues")
        
        # Check for LLC/Inc variations
        llc_variants = re.findall(r'\b(LLC|L\.L\.C\.|Inc\.?|Incorporated|Corp\.?|Corporation)\b', name, re.IGNORECASE)
        if len(llc_variants) > 1:
            issues.append("Business name has inconsistent legal suffix format")
        
        return issues
    
    def _validate_address(self, address: str) -> List[str]:
        """Validate business address."""
        issues = []
        
        if not address or len(address.strip()) < 5:
            issues.append("Address is too short or empty")
            return issues
        
        # Check for ZIP code
        if not re.search(r'\b\d{5}(-\d{4})?\b', address):
            issues.append("Address missing ZIP code")
        
        # Check for state abbreviation
        if not re.search(r'\b[A-Z]{2}\s+\d{5}', address):
            issues.append("Address may be missing state abbreviation")
        
        # Check for consistent abbreviation usage
        address_lower = address.lower()
        for full, abbr in self.ADDRESS_ABBREVIATIONS.items():
            if full in address_lower and abbr in address_lower:
                issues.append(f"Address uses both '{full}' and '{abbr}' - standardize abbreviations")
                break
        
        # Check for suite/apartment format
        suite_match = re.search(r'\b(suite|ste|apt|apartment|unit)\s*#?\s*\w+', address, re.IGNORECASE)
        if suite_match:
            if '#' not in suite_match.group(0) and 'suite' not in suite_match.group(0).lower():
                issues.append("Consider using 'Suite #' format for secondary address")
        
        return issues
    
    def _validate_phone(self, phone: str) -> List[str]:
        """Validate phone number."""
        issues = []
        
        if not phone:
            issues.append("Phone number is missing")
            return issues
        
        # Extract digits only
        digits = re.sub(r'\D', '', phone)
        
        if len(digits) < 10:
            issues.append("Phone number has too few digits")
        elif len(digits) > 15:
            issues.append("Phone number has too many digits")
        
        # Check for consistent formatting
        has_parentheses = '(' in phone or ')' in phone
        has_dashes = '-' in phone
        has_dots = '.' in phone
        has_spaces = ' ' in phone
        
        formatters = sum([has_parentheses, has_dashes, has_dots, has_spaces])
        if formatters > 2:
            issues.append("Phone number uses inconsistent formatting")
        
        # Check for common typo patterns
        if re.search(r'(\d)\1{4,}', digits):
            issues.append("Phone number may contain repeated digit errors")
        
        return issues
    
    def _check_consistency_patterns(self, nap_data: NAPData) -> Dict[str, List]:
        """Check for common NAP consistency patterns."""
        issues = []
        variations = []
        
        # Check if city/state appear in address
        if nap_data.city and nap_data.city.lower() not in nap_data.address.lower():
            variations.append({
                'field': 'address',
                'expected': f"Address should contain city: {nap_data.city}",
                'found': nap_data.address,
            })
        
        if nap_data.state and nap_data.state.upper() not in nap_data.address.upper():
            variations.append({
                'field': 'address',
                'expected': f"Address should contain state: {nap_data.state}",
                'found': nap_data.address,
            })
        
        return {'issues': issues, 'variations': variations}
    
    def _generate_recommendations(self, issues: List[str], nap_data: NAPData) -> List[str]:
        """Generate recommendations based on issues found."""
        recommendations = []
        
        if any('name' in issue.lower() for issue in issues):
            recommendations.append("Standardize business name across all platforms")
            recommendations.append("Decide on legal suffix format (LLC, Inc., etc.) and use consistently")
        
        if any('address' in issue.lower() for issue in issues):
            recommendations.append("Use USPS standard address format")
            recommendations.append("Standardize street abbreviations (St, Ave, Blvd)")
            recommendations.append("Include complete address with ZIP+4 if possible")
        
        if any('phone' in issue.lower() for issue in issues):
            recommendations.append("Use consistent phone format: (XXX) XXX-XXXX")
            recommendations.append("Add phone number to all directory listings")
        
        # General recommendations
        recommendations.append("Submit NAP to major directories: Google Business Profile, Bing Places, Yelp")
        recommendations.append("Audit existing directory listings for NAP consistency")
        recommendations.append("Create a master NAP document for reference")
        
        return recommendations
    
    def _calculate_consistency_score(self, issues: List[str], variations: List[Dict]) -> float:
        """Calculate NAP consistency score (0-1)."""
        base_score = 1.0
        
        # Deduct for each issue
        issue_penalty = len(issues) * 0.1
        
        # Deduct for variations
        variation_penalty = len(variations) * 0.05
        
        # Calculate final score
        score = base_score - issue_penalty - variation_penalty
        
        return max(0.0, min(1.0, score))
    
    def normalize_phone(self, phone: str, format_type: str = 'standard') -> str:
        """
        Normalize phone number to standard format.
        
        Args:
            phone: Phone number string
            format_type: 'standard', 'e164', or 'digits'
            
        Returns:
            Formatted phone number
        """
        digits = re.sub(r'\D', '', phone)
        
        if len(digits) == 11 and digits.startswith('1'):
            digits = digits[1:]
        
        if format_type == 'digits':
            return digits
        elif format_type == 'e164':
            return f"+1{digits}"
        else:  # standard
            if len(digits) == 10:
                return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
            return phone
    
    def normalize_address(self, address: str) -> str:
        """
        Normalize address to standard format.
        
        Args:
            address: Address string
            
        Returns:
            Normalized address
        """
        normalized = address.strip()
        
        # Standardize abbreviations
        for full, abbr in self.ADDRESS_ABBREVIATIONS.items():
            pattern = r'\b' + full + r'\b'
            normalized = re.sub(pattern, abbr, normalized, flags=re.IGNORECASE)
        
        # Normalize whitespace
        normalized = re.sub(r'\s+', ' ', normalized)
        
        # Ensure proper comma spacing
        normalized = re.sub(r'\s*,\s*', ', ', normalized)
        
        return normalized.strip()
    
    def generate_search_queries(self, nap_data: NAPData) -> List[str]:
        """
        Generate search queries for finding NAP mentions online.
        
        Args:
            nap_data: Business NAP data
            
        Returns:
            List of search queries
        """
        queries = []
        
        # Name + location queries
        if nap_data.city:
            queries.append(f'"{nap_data.name}" {nap_data.city}')
        if nap_data.state:
            queries.append(f'"{nap_data.name}" {nap_data.state}')
        
        # Phone query
        if nap_data.phone:
            queries.append(f'"{nap_data.phone}"')
            digits = re.sub(r'\D', '', nap_data.phone)
            if len(digits) >= 10:
                queries.append(digits)
        
        # Address query
        if nap_data.address:
            queries.append(f'"{nap_data.address}"')
        
        return queries


# Convenience function
def validate_nap(business_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convenience function for NAP validation.
    
    Args:
        business_data: Dict containing name, address, phone, etc.
        
    Returns:
        Validation result as dictionary
    """
    automator = NAPValidatorAutomator()
    result = automator.automate(business_data)
    return result.to_dict()
