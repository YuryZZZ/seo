"""Google My Business Optimizer for SEO/GEO Framework.

Provides optimization tools for GMB profiles, including category suggestions,
description optimization, post ideas, photo recommendations, and Q&A analysis.
"""

from dataclasses import dataclass
from typing import List, Dict, Optional
import re


@dataclass
class GMBProfile:
    """Represents a Google My Business profile."""
    name: str
    category: str
    description: str
    address: str
    phone: str


class GMBOptimizer:
    """Optimizer for Google My Business profiles."""
    
    def __init__(self) -> None:
        """Initialize the GMB optimizer."""
        self._category_map: Dict[str, List[str]] = {
            "restaurant": ["Restaurant", "Food", "Cafe", "Bar"],
            "retail": ["Store", "Shopping", "Retail"],
            "service": ["Service", "Professional Service", "Contractor"],
            "health": ["Health", "Medical", "Dentist", "Doctor"],
            "beauty": ["Beauty Salon", "Spa", "Barber Shop", "Nail Salon"],
            "fitness": ["Gym", "Fitness Center", "Yoga Studio", "Sports Club"],
            "automotive": ["Auto Repair", "Car Dealer", "Car Wash", "Tire Shop"],
            "real_estate": ["Real Estate Agency", "Property Management"],
        }
        self._photo_suggestions: Dict[str, List[str]] = {
            "restaurant": ["Interior dining area", "Exterior building", "Signature dishes", "Menu items", "Staff photos"],
            "retail": ["Storefront", "Product displays", "Interior layout", "Staff", "Featured products"],
            "service": ["Team photos", "Office/workspace", "Before/after work", "Equipment", "Service vehicles"],
            "health": ["Waiting area", "Treatment rooms", "Staff credentials", "Equipment", "Patient testimonials area"],
            "beauty": ["Salon interior", "Styling stations", "Product lines", "Before/after transformations", "Team photos"],
            "fitness": ["Workout floor", "Equipment", "Group classes", "Locker rooms", "Trainer photos"],
            "automotive": ["Service bays", "Waiting area", "Vehicle displays", "Certifications", "Team photos"],
            "real_estate": ["Office interior", "Sold properties", "Team photos", "Community involvement", "Awards"],
        }
    
    def suggest_category(self, business_type: str) -> List[str]:
        """Suggest GMB categories based on business type.
        
        Args:
            business_type: Type of business (e.g., "restaurant", "retail")
            
        Returns:
            List of suggested category strings
        """
        business_type_lower = business_type.lower().replace(" ", "_")
        return self._category_map.get(business_type_lower, ["Local Business", "Service"])
    
    def optimize_description(self, description: str, max_length: int = 750) -> str:
        """Optimize GMB description for length and impact.
        
        Args:
            description: Raw business description
            max_length: Maximum character length (default 750 per GMB limits)
            
        Returns:
            Optimized description string
        """
        # Remove excessive whitespace
        optimized = re.sub(r'\s+', ' ', description).strip()
        
        # Truncate if exceeds max length
        if len(optimized) > max_length:
            optimized = optimized[:max_length].rsplit(' ', 1)[0]
        
        return optimized
    
    def suggest_posts(self, profile: GMBProfile) -> List[Dict]:
        """Suggest post ideas for GMB profile.
        
        Args:
            profile: GMBProfile instance
            
        Returns:
            List of post suggestion dictionaries
        """
        posts = [
            {
                "type": "update",
                "title": f"Welcome to {profile.name}",
                "content": f"Visit us at {profile.address}. Call {profile.phone} for inquiries."
            },
            {
                "type": "offer",
                "title": "Special Offer",
                "content": "Check out our latest promotions and special deals!"
            },
            {
                "type": "event",
                "title": "Upcoming Event",
                "content": "Join us for our next special event. Stay tuned for details!"
            },
            {
                "type": "product",
                "title": "Featured Product",
                "content": "Discover our most popular products and services."
            }
        ]
        return posts
    
    def suggest_photos(self, category: str) -> List[str]:
        """Suggest photo types for GMB profile.
        
        Args:
            category: Business category
            
        Returns:
            List of photo suggestion strings
        """
        category_lower = category.lower().replace(" ", "_")
        return self._photo_suggestions.get(category_lower, [
            "Business exterior",
            "Interior workspace",
            "Team photos",
            "Product/service shots",
            "Customer interactions"
        ])
    
    def analyze_qa(self, questions: List[Dict]) -> List[Dict]:
        """Analyze Q&A section for missing information.
        
        Args:
            questions: List of question dictionaries with 'question' and 'answer' keys
            
        Returns:
            List of analysis result dictionaries
        """
        analysis = []
        for q in questions:
            has_answer = bool(q.get('answer', '').strip())
            analysis.append({
                "question": q.get('question', ''),
                "has_answer": has_answer,
                "needs_attention": not has_answer,
                "suggested_answer": "" if has_answer else "Consider adding a helpful response"
            })
        return analysis
