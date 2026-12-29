"""Alt Text Generator for SEO/GEO Framework.
Provides AI-powered alt text generation and quality evaluation for images.
"""
from typing import Optional, Dict
import logging
import re

logger = logging.getLogger(__name__)


class AltTextGenerator:
    """Generate and evaluate alt text for images to improve accessibility and SEO."""
    
    def __init__(self, ml_model_path: str = None):
        """Initialize the alt text generator.
        
        Args:
            ml_model_path: Path to ML model for image analysis (optional)
        """
        self.model_path = ml_model_path
        self._loaded_model = None
        logger.info(f"AltTextGenerator initialized (model_path={ml_model_path})")
    
    def generate_alt_text(self, image_url: str, context_html: str = None) -> str:
        """Generate descriptive alt text for an image.
        
        Uses image analysis combined with surrounding context to generate
        meaningful, SEO-friendly alt text.
        
        Args:
            image_url: URL or path to the image
            context_html: Optional surrounding HTML context
            
        Returns:
            Generated alt text description
        """
        image_analysis = self._analyze_image(image_url)
        
        if context_html:
            context_hints = self._extract_context_hints(context_html)
            if context_hints:
                return f"{image_analysis} - {context_hints}"
        
        return f"Image showing {image_analysis}"
    
    def evaluate_existing_alt(self, alt_text: str, image_context: str = None) -> float:
        """Evaluate the quality of existing alt text.
        
        Returns a quality score between 0.0 and 1.0 based on:
        - Length appropriateness
        - Absence of file extensions
        - Descriptive quality (not generic phrases)
        - Context relevance
        
        Args:
            alt_text: The existing alt text to evaluate
            image_context: Optional context about the image
            
        Returns:
            Quality score from 0.0 (poor) to 1.0 (excellent)
        """
        if not alt_text or not isinstance(alt_text, str):
            return 0.0
        
        alt_text = alt_text.strip()
        score = 0.0
        text_lower = alt_text.lower()
        
        # Length check (descriptive but not too long)
        if 10 <= len(alt_text) <= 125:
            score += 0.3
        elif len(alt_text) > 5:
            score += 0.15
        
        # Check for file extensions (bad practice)
        file_extensions = ('.jpg', '.jpeg', '.png', '.gif', '.svg', '.webp', '.bmp')
        if not alt_text.lower().endswith(file_extensions):
            score += 0.25
        else:
            score -= 0.2
        
        # Check for generic phrases
        generic_phrases = ('image', 'picture', 'photo', 'graphic', 'pic')
        if not any(phrase in text_lower for phrase in generic_phrases):
            score += 0.25
        else:
            score -= 0.1
        
        # Check for "click here" or URL patterns in alt text
        if 'click here' in text_lower or 'http' in text_lower:
            score -= 0.2
        
        # Context relevance bonus
        if image_context and len(alt_text) > 15:
            context_keywords = set(image_context.lower().split())
            alt_keywords = set(text_lower.split())
            overlap = context_keywords & alt_keywords
            if len(overlap) >= 2:
                score += 0.2
        
        # Bonus for specific descriptive content (numbers, proper nouns)
        if re.search(r'\b\d+\b', alt_text) or re.search(r'\b[A-Z][a-z]+', alt_text):
            score += 0.1
        
        return max(0.0, min(1.0, score))
    
    def suggest_improvements(self, alt_text: str, image_url: str = None) -> Dict[str, str]:
        """Suggest improvements for existing alt text.
        
        Args:
            alt_text: Current alt text
            image_url: Optional image URL for analysis
            
        Returns:
            Dictionary with suggestions and improved version
        """
        suggestions = []
        improved = alt_text
        
        # Check length
        if len(alt_text) < 10:
            suggestions.append("Alt text is too short - add more detail")
        elif len(alt_text) > 125:
            suggestions.append("Alt text is too long - keep it concise")
        
        # Check for file extensions
        if any(alt_text.lower().endswith(ext) for ext in ('.jpg', '.png', '.gif')):
            suggestions.append("Remove file extension from alt text")
            improved = re.sub(r'\.\w{3,4}$', '', improved)
        
        # Check for generic phrases
        if 'image' in alt_text.lower():
            suggestions.append("Remove generic word 'image' - describe what it shows")
            improved = re.sub(r'\bimage\s+(of\s+)?', '', improved, flags=re.IGNORECASE)
        
        return {
            'original': alt_text,
            'improved': improved.strip(),
            'suggestions': suggestions,
            'quality_score': self.evaluate_existing_alt(alt_text)
        }
    
    def _analyze_image(self, image_url: str) -> str:
        """Analyze image content using ML or heuristics.
        
        Placeholder for ML-based image analysis. In production,
        this would use computer vision to describe image contents.
        
        Args:
            image_url: URL or path to the image
            
        Returns:
            Description of image content
        """
        # Placeholder - production would use actual ML model
        # Could analyze filename for hints
        filename = image_url.split('/')[-1] if '/' in image_url else image_url
        filename = re.sub(r'\.\w{3,4}$', '', filename).replace('-', ' ').replace('_', ' ')
        
        if len(filename) > 3 and not filename.isdigit():
            return f"{filename}"
        
        return "descriptive content"
    
    def _extract_context_hints(self, context_html: str) -> Optional[str]:
        """Extract contextual hints from surrounding HTML.
        
        Args:
            context_html: Surrounding HTML content
            
        Returns:
            Contextual description or None
        """
        # Simple heuristic - look for captions or nearby text
        if 'caption' in context_html.lower():
            return "as shown in figure caption"
        return None
