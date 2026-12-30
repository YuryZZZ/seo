"""A/B Test Implementation for SEO Experiments.

Provides variant assignment, traffic allocation, and result tracking.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import random
import hashlib


@dataclass
class Variant:
    """A/B Test Variant Configuration.
    
    Attributes:
        id: Unique identifier for the variant
        name: Human-readable name
        weight: Traffic allocation weight (default: 1.0)
        config: Additional configuration for this variant
    """
    id: str
    name: str
    weight: float = 1.0  # Traffic allocation weight
    config: Dict[str, Any] = field(default_factory=dict)


class ABTest:
    """A/B Test Manager for SEO Experiments.
    
    Manages variant assignment, traffic allocation, and result tracking.
    
    Attributes:
        test_id: Unique test identifier
        name: Test name
        variants: Dictionary of variant_id -> Variant
        traffic_percentage: Percentage of traffic to include in test (0-100)
        start_date: Test start date
        end_date: Test end date (optional)
        _results: Internal results tracking
    """
    
    def __init__(
        self,
        test_id: str,
        name: str,
        variants: List[Variant],
        traffic_percentage: float = 100.0,
        start_date: datetime = None,
        end_date: datetime = None
    ):
        """Initialize A/B Test.
        
        Args:
            test_id: Unique test identifier
            name: Test name
            variants: List of variants
            traffic_percentage: Percentage of traffic to include (0-100)
            start_date: Test start date (default: current UTC time)
            end_date: Test end date (optional)
        """
        self.test_id = test_id
        self.name = name
        self.variants = {v.id: v for v in variants}
        self.traffic_percentage = traffic_percentage
        self.start_date = start_date or datetime.now(timezone.utc)
        self.end_date = end_date
        self._results: Dict[str, Dict] = {v.id: {'impressions': 0, 'conversions': 0} for v in variants}
    
    def assign_variant(self, user_id: str) -> Optional[Variant]:
        """Assign a variant to a user based on consistent hashing.
        
        Args:
            user_id: Unique user identifier
            
        Returns:
            Assigned Variant or None if user not in test
        """
        # Consistent assignment based on user_id hash
        hash_val = int(hashlib.md5(f"{self.test_id}:{user_id}".encode()).hexdigest(), 16)
        if (hash_val % 100) >= self.traffic_percentage:
            return None  # User not in test
        
        # Weighted random assignment
        total_weight = sum(v.weight for v in self.variants.values())
        rand_val = (hash_val % 10000) / 10000 * total_weight
        cumulative = 0
        for variant in self.variants.values():
            cumulative += variant.weight
            if rand_val <= cumulative:
                return variant
        return list(self.variants.values())[0]
    
    def record_impression(self, variant_id: str) -> None:
        """Record an impression for a variant.
        
        Args:
            variant_id: Variant identifier
        """
        if variant_id in self._results:
            self._results[variant_id]['impressions'] += 1
    
    def record_conversion(self, variant_id: str) -> None:
        """Record a conversion for a variant.
        
        Args:
            variant_id: Variant identifier
        """
        if variant_id in self._results:
            self._results[variant_id]['conversions'] += 1
    
    def get_results(self) -> Dict[str, Dict]:
        """Get current test results.
        
        Returns:
            Dictionary of variant_id -> results
        """
        return self._results.copy()
    
    def is_active(self) -> bool:
        """Check if test is currently active.
        
        Returns:
            True if test is active, False otherwise
        """
        now = datetime.now(timezone.utc)
        if self.end_date:
            end_utc = (
                self.end_date.astimezone(timezone.utc)
                if self.end_date.tzinfo is not None
                else self.end_date.replace(tzinfo=timezone.utc)
            )
            if now > end_utc:
                return False
        start_utc = (
            self.start_date.astimezone(timezone.utc)
            if self.start_date.tzinfo is not None
            else self.start_date.replace(tzinfo=timezone.utc)
        )
        return now >= start_utc
