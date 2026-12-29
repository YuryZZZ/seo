"""
Review Snippet Automator (G6)
Validates review schema data for rich snippets.
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class ReviewSnippetAutomator(BaseAutomator):
    """
    Review Snippet Automator for SEO schema validation.
    Validates and optimizes review data for rich snippet eligibility.
    """
    
    required_fields: List[str] = field(default_factory=lambda: [
        "@type", "itemReviewed", "reviewRating", "author", "datePublished"
    ])
    
    rating_min: float = 1.0
    rating_max: float = 5.0
    
    def validate(self, review_data: Dict[str, Any]) -> AutomatorResult:
        """
        Validate review schema data.
        
        Args:
            review_data: Dictionary containing review schema data
            
        Returns:
            AutomatorResult with validation status and recommendations
        """
        recommendations = []
        errors = []
        warnings = []
        
        if not review_data:
            return AutomatorResult(
                success=False,
                data={"valid": False, "errors": ["Review data is empty"]},
                recommendations=["Provide review data to validate"]
            )
        
        # Check required fields
        missing_fields = self._check_required_fields(review_data)
        if missing_fields:
            errors.append(f"Missing required fields: {', '.join(missing_fields)}")
        
        # Validate rating
        rating_result = self._validate_rating(review_data.get("reviewRating", {}))
        if rating_result.get("error"):
            errors.append(rating_result["error"])
        if rating_result.get("warning"):
            warnings.append(rating_result["warning"])
        
        # Validate author
        author_result = self._validate_author(review_data.get("author"))
        if author_result.get("error"):
            errors.append(author_result["error"])
        
        # Validate date
        date_result = self._validate_date(review_data.get("datePublished"))
        if date_result.get("warning"):
            warnings.append(date_result["warning"])
        
        # Validate item reviewed
        if "itemReviewed" not in review_data:
            errors.append("Missing itemReviewed field")
        
        # Check for rich snippet optimization
        optimization_score = self._calculate_optimization_score(review_data, errors, warnings)
        
        # Generate recommendations
        if errors:
            recommendations.append("Fix schema errors before publishing")
        if warnings:
            recommendations.extend(warnings)
        if optimization_score < 0.8:
            recommendations.append("Consider adding more review details for better rich snippet display")
        
        # Check for aggregate rating
        if "aggregateRating" not in review_data:
            recommendations.append("Consider adding aggregateRating for star display in search results")
        
        return AutomatorResult(
            success=len(errors) == 0,
            data={
                "valid": len(errors) == 0,
                "errors": errors,
                "warnings": warnings,
                "optimization_score": optimization_score,
                "rich_snippet_eligible": len(errors) == 0 and optimization_score >= 0.6
            },
            recommendations=recommendations
        )
    
    def _check_required_fields(self, data: Dict) -> List[str]:
        """Check for missing required fields."""
        return [field for field in self.required_fields if field not in data]
    
    def _validate_rating(self, rating_data: Dict) -> Dict:
        """Validate rating value and range."""
        result = {}
        
        if not rating_data:
            result["error"] = "reviewRating is missing or empty"
            return result
        
        rating_value = rating_data.get("ratingValue")
        if rating_value is None:
            result["error"] = "ratingValue is required in reviewRating"
            return result
        
        try:
            rating = float(rating_value)
            if rating < self.rating_min or rating > self.rating_max:
                result["warning"] = f"Rating {rating} outside typical range ({self.rating_min}-{self.rating_max})"
        except (ValueError, TypeError):
            result["error"] = f"Invalid ratingValue: {rating_value}"
        
        # Check bestRating/worstRating
        if "bestRating" not in rating_data:
            result["warning"] = result.get("warning", "") + " Consider specifying bestRating"
        
        return result
    
    def _validate_author(self, author_data: Any) -> Dict:
        """Validate author field."""
        result = {}
        
        if not author_data:
            result["error"] = "author field is required"
            return result
        
        if isinstance(author_data, dict):
            if "name" not in author_data:
                result["error"] = "author.name is required when author is an object"
        elif isinstance(author_data, str):
            if len(author_data.strip()) == 0:
                result["error"] = "author cannot be empty string"
        
        return result
    
    def _validate_date(self, date_str: str) -> Dict:
        """Validate datePublished field."""
        result = {}
        
        if not date_str:
            result["warning"] = "datePublished is recommended for fresh content signals"
            return result
        
        # Basic ISO date format check
        import re
        iso_pattern = r"^\d{4}-\d{2}-\d{2}"
        if not re.match(iso_pattern, str(date_str)):
            result["warning"] = "datePublished should be in ISO 8601 format (YYYY-MM-DD)"
        
        return result
    
    def _calculate_optimization_score(self, data: Dict, errors: List, warnings: List) -> float:
        """Calculate optimization score (0-1)."""
        score = 1.0
        
        # Deduct for errors
        score -= len(errors) * 0.3
        
        # Deduct for warnings
        score -= len(warnings) * 0.1
        
        # Bonus for optional rich fields
        optional_fields = ["reviewBody", "pros", "cons", "aggregateRating"]
        present_optional = sum(1 for f in optional_fields if f in data)
        score += present_optional * 0.05
        
        return max(0.0, min(1.0, score))
