"""
Keyword Density Optimizer - Calculate and optimize keyword density.
"""
from typing import Dict, List, Tuple
import re
from collections import Counter


class KeywordDensityOptimizer:
    """Optimize keyword density and detect keyword stuffing."""
    
    def __init__(self, target_density_range: Tuple[float, float] = (1.0, 2.5)):
        """
        Initialize with target density range (percentage).
        
        Args:
            target_density_range: Min and max acceptable density percentage
        """
        self.target_min = target_density_range[0]
        self.target_max = target_density_range[1]
        self.stuffing_threshold = 3.0  # Flag anything above 3%
    
    def _tokenize(self, text: str) -> List[str]:
        """Tokenize text into lowercase words."""
        return re.findall(r'\b[a-zA-Z]+\b', text.lower())
    
    def _count_keyword_occurrences(self, text: str, keyword: str) -> int:
        """Count keyword occurrences (case-insensitive, whole word)."""
        words = self._tokenize(text)
        keyword_lower = keyword.lower().strip()
        
        # Handle multi-word keywords
        if ' ' in keyword_lower:
            return len(re.findall(r'\b' + re.escape(keyword_lower) + r'\b', text.lower()))
        
        return sum(1 for word in words if word == keyword_lower)
    
    def calculate_density(self, text: str, keyword: str) -> float:
        """
        Calculate keyword density as percentage.
        
        Formula: (keyword_count / total_words) * 100
        
        Args:
            text: Content text
            keyword: Target keyword or phrase
            
        Returns:
            Density percentage
        """
        words = self._tokenize(text)
        total_words = len(words)
        
        if total_words == 0:
            return 0.0
        
        keyword_count = self._count_keyword_occurrences(text, keyword)
        density = (keyword_count / total_words) * 100
        
        return round(density, 2)
    
    def detect_keyword_stuffing(self, text: str, keywords: List[str]) -> List[Tuple[str, float]]:
        """
        Detect potential keyword stuffing (>3% density).
        
        Args:
            text: Content text
            keywords: List of keywords to check
            
        Returns:
            List of (keyword, density) tuples for stuffed keywords
        """
        stuffed = []
        for keyword in keywords:
            density = self.calculate_density(text, keyword)
            if density > self.stuffing_threshold:
                stuffed.append((keyword, density))
        
        # Sort by density descending
        return sorted(stuffed, key=lambda x: x[1], reverse=True)
    
    def get_all_densities(self, text: str, keywords: List[str]) -> Dict[str, float]:
        """Get density for all specified keywords."""
        return {kw: self.calculate_density(text, kw) for kw in keywords}
    
    def analyze_keyword_distribution(self, text: str, keyword: str) -> Dict:
        """
        Analyze how keyword is distributed through text.
        
        Returns:
            Distribution analysis with positions
        """
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        keyword_lower = keyword.lower()
        
        paragraph_counts = []
        for i, para in enumerate(paragraphs):
            count = self._count_keyword_occurrences(para, keyword)
            if count > 0:
                paragraph_counts.append({
                    "paragraph": i + 1,
                    "count": count,
                    "density": round((count / max(len(self._tokenize(para)), 1)) * 100, 2)
                })
        
        total_occurrences = sum(p["count"] for p in paragraph_counts)
        
        return {
            "keyword": keyword,
            "total_occurrences": total_occurrences,
            "paragraphs_with_keyword": len(paragraph_counts),
            "total_paragraphs": len(paragraphs),
            "distribution": paragraph_counts,
            "evenly_distributed": len(paragraph_counts) >= len(paragraphs) * 0.5 if paragraphs else True
        }
    
    def suggest_optimizations(self, text: str, target_keywords: List[str]) -> Dict:
        """
        Suggest optimizations for keyword usage.
        
        Returns:
            Optimization suggestions dictionary
        """
        words = self._tokenize(text)
        total_words = len(words)
        
        suggestions = {
            "current_densities": {},
            "under_target": [],
            "over_target": [],
            "stuffed_keywords": [],
            "recommendations": [],
            "optimal_counts": {}
        }
        
        for keyword in target_keywords:
            density = self.calculate_density(text, keyword)
            suggestions["current_densities"][keyword] = density
            
            # Calculate optimal count for target range
            target_count_min = int((self.target_min / 100) * total_words)
            target_count_max = int((self.target_max / 100) * total_words)
            current_count = self._count_keyword_occurrences(text, keyword)
            
            suggestions["optimal_counts"][keyword] = {
                "min": max(1, target_count_min),
                "max": max(2, target_count_max),
                "current": current_count
            }
            
            if density < self.target_min:
                suggestions["under_target"].append({
                    "keyword": keyword,
                    "current_density": density,
                    "target_min": self.target_min,
                    "needed_mentions": max(1, target_count_min - current_count)
                })
                suggestions["recommendations"].append(
                    f"Increase '{keyword}' usage by {max(1, target_count_min - current_count)} mentions"
                )
            elif density > self.stuffing_threshold:
                suggestions["stuffed_keywords"].append({
                    "keyword": keyword,
                    "density": density,
                    "excess_mentions": current_count - target_count_max
                })
                suggestions["recommendations"].append(
                    f"Reduce '{keyword}' by {current_count - target_count_max} mentions to avoid stuffing"
                )
            elif density > self.target_max:
                suggestions["over_target"].append({
                    "keyword": keyword,
                    "current_density": density,
                    "target_max": self.target_max
                })
                suggestions["recommendations"].append(
                    f"Consider reducing '{keyword}' slightly (currently {density}%)"
                )
        
        # Check for missing keywords
        words_in_text = set(words)
        for keyword in target_keywords:
            keyword_parts = keyword.lower().split()
            if not any(part in words_in_text for part in keyword_parts):
                suggestions["recommendations"].append(
                    f"Add '{keyword}' - currently missing from content"
                )
        
        suggestions["is_optimized"] = (
            len(suggestions["under_target"]) == 0 and 
            len(suggestions["stuffed_keywords"]) == 0
        )
        
        return suggestions
    
    def optimize_text(self, text: str, target_keywords: List[str]) -> Dict:
        """
        Full optimization analysis with actionable insights.
        
        Returns:
            Complete optimization report
        """
        stuffing = self.detect_keyword_stuffing(text, target_keywords)
        
        return {
            "stuffing_detected": len(stuffing) > 0,
            "stuffed_keywords": stuffing,
            "optimization": self.suggest_optimizations(text, target_keywords),
            "keyword_distribution": {
                kw: self.analyze_keyword_distribution(text, kw) 
                for kw in target_keywords
            }
        }
