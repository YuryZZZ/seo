"""
Alt Text Automator (F7)
Generates optimized alt text for images.
"""
from typing import List, Dict, Any
from dataclasses import dataclass, field
from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class AltTextAutomator(BaseAutomator):
    """
    Alt Text Automator for SEO image optimization.
    Generates optimized alt text for images based on context and keywords.
    """
    
    max_length: int = 125
    min_length: int = 10
    
    def optimize(self, image_url: str, context: str, keywords: List[str]) -> AutomatorResult:
        """
        Generate optimized alt text for an image.
        
        Args:
            image_url: URL or path of the image
            context: Surrounding text content for context
            keywords: Target keywords to include
            
        Returns:
            AutomatorResult with optimized alt text and recommendations
        """
        recommendations = []
        
        if not image_url:
            return AutomatorResult(
                success=False,
                data={"alt_text": "", "error": "Image URL is required"},
                recommendations=["Provide a valid image URL"]
            )
        
        # Extract filename for context
        filename = self._extract_filename(image_url)
        
        # Generate base alt text
        alt_text = self._generate_alt_text(filename, context, keywords)
        
        # Optimize length
        if len(alt_text) > self.max_length:
            alt_text = self._truncate_smartly(alt_text, self.max_length)
            recommendations.append(f"Alt text truncated to {self.max_length} characters")
        
        if len(alt_text) < self.min_length:
            recommendations.append(f"Alt text is short ({len(alt_text)} chars). Consider adding more descriptive text.")
        
        # Check keyword inclusion
        keywords_included = self._check_keyword_inclusion(alt_text, keywords)
        if keywords_included < len(keywords):
            recommendations.append(f"Only {keywords_included}/{len(keywords)} keywords included in alt text")
        
        # Validate alt text quality
        quality_score = self._calculate_quality_score(alt_text, keywords)
        
        return AutomatorResult(
            success=True,
            data={
                "alt_text": alt_text,
                "length": len(alt_text),
                "keywords_included": keywords_included,
                "quality_score": quality_score,
                "filename": filename
            },
            recommendations=recommendations
        )
    
    def _extract_filename(self, url: str) -> str:
        """Extract filename from URL or path."""
        if not url:
            return ""
        # Get last segment
        filename = url.split("/")[-1].split("\\")[-1]
        # Remove extension
        if "." in filename:
            filename = ".".join(filename.split(".")[:-1])
        # Convert hyphens/underscores to spaces
        return filename.replace("-", " ").replace("_", " ").strip()
    
    def _generate_alt_text(self, filename: str, context: str, keywords: List[str]) -> str:
        """Generate alt text from available information."""
        parts = []
        
        # Start with primary keyword if available
        if keywords:
            parts.append(keywords[0])
        
        # Add descriptive filename context
        if filename and filename.lower() not in [kw.lower() for kw in keywords]:
            parts.append(filename)
        
        # Add context-derived description (first 50 chars)
        if context:
            context_preview = context[:100].strip()
            if context_preview and len(parts) < 2:
                parts.append(context_preview)
        
        alt_text = " - ".join(parts) if parts else "Image"
        return alt_text
    
    def _truncate_smartly(self, text: str, max_len: int) -> str:
        """Truncate text at word boundary."""
        if len(text) <= max_len:
            return text
        truncated = text[:max_len]
        last_space = truncated.rfind(" ")
        if last_space > max_len * 0.7:
            truncated = truncated[:last_space]
        return truncated.strip()
    
    def _check_keyword_inclusion(self, alt_text: str, keywords: List[str]) -> int:
        """Count how many keywords are included in alt text."""
        alt_lower = alt_text.lower()
        return sum(1 for kw in keywords if kw.lower() in alt_lower)
    
    def _calculate_quality_score(self, alt_text: str, keywords: List[str]) -> float:
        """Calculate quality score for alt text (0-1)."""
        score = 0.5  # Base score
        
        # Length bonus
        if self.min_length <= len(alt_text) <= self.max_length:
            score += 0.2
        elif len(alt_text) >= self.min_length:
            score += 0.1
        
        # Keyword bonus
        keyword_ratio = self._check_keyword_inclusion(alt_text, keywords) / max(len(keywords), 1)
        score += keyword_ratio * 0.3
        
        return min(score, 1.0)
