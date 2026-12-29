"""
Image Automators (Section F)
F1-F16: Image URL, filename, alt text, and caption automators for 4 image sets.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
from enum import Enum


class AutomationLevel(Enum):
    FULL = "full"
    PARTIAL = "partial"
    MANUAL = "manual"


@dataclass
class AutomatorResult:
    """Standard result from any automator."""
    success: bool
    data: Dict[str, Any]
    field_id: str
    message: str = ""
    confidence: float = 1.0
    suggestions: List[str] = field(default_factory=list)


@dataclass
class ImageURLAutomator:
    """
    F1/F5/F9/F13: Validates and optimizes image URLs for SEO.
    """
    field_id: str = "F1"
    description: str = "Validates and optimizes image URLs for SEO"
    automation_level: AutomationLevel = AutomationLevel.PARTIAL
    requires_api: bool = False
    
    # Valid image extensions
    VALID_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.svg', '.avif'}
    CDN_PATTERNS = ['cdn', 'cloudfront', 'cloudinary', 'imgix', 'fastly', 'akamai']
    
    def run(self, url: str, image_context: Optional[str] = None) -> AutomatorResult:
        """
        Validate URL format, check for CDN usage, suggest optimizations.
        
        Args:
            url: The image URL to validate
            image_context: Optional context about the image for suggestions
            
        Returns:
            AutomatorResult with optimized_url, is_valid, suggestions
        """
        if not url:
            return AutomatorResult(
                success=False,
                data={"optimized_url": "", "is_valid": False, "suggestions": ["URL is required"]},
                field_id=self.field_id,
                message="Empty URL provided",
                confidence=0.0
            )
        
        suggestions = []
        is_valid = True
        issues = []
        
        # Check HTTPS
        if not url.startswith('https://'):
            if url.startswith('http://'):
                suggestions.append("Use HTTPS instead of HTTP for better security and SEO")
                is_valid = False
                issues.append("non-https")
            else:
                suggestions.append("URL should start with https://")
                is_valid = False
                issues.append("invalid-protocol")
        
        # Check image extension
        url_lower = url.lower().split('?')[0]  # Remove query params for extension check
        has_valid_ext = any(url_lower.endswith(ext) for ext in self.VALID_EXTENSIONS)
        
        if not has_valid_ext:
            suggestions.append("Use standard image extension (.jpg, .png, .webp, .gif)")
            issues.append("missing-image-extension")
        
        # Check for CDN usage
        uses_cdn = any(cdn in url_lower for cdn in self.CDN_PATTERNS)
        if not uses_cdn:
            suggestions.append("Consider using a CDN for faster image delivery")
        
        # Check for URL length
        if len(url) > 200:
            suggestions.append("URL is long; consider shorter paths for better readability")
        
        # Check for special characters that may need encoding
        if re.search(r'\s', url):
            suggestions.append("URL contains spaces; use hyphens instead")
            is_valid = False
            issues.append("spaces-in-url")
        
        # Check for dynamic parameters
        if '?' in url:
            suggestions.append("Consider clean URLs without query parameters for caching")
        
        optimized_url = url
        if url.startswith('http://'):
            optimized_url = 'https://' + url[7:]
        
        return AutomatorResult(
            success=True,
            data={
                "optimized_url": optimized_url,
                "is_valid": is_valid,
                "uses_cdn": uses_cdn,
                "suggestions": suggestions,
                "issues": issues
            },
            field_id=self.field_id,
            message="URL validated" if is_valid else "URL has issues",
            confidence=0.9 if is_valid else 0.6,
            suggestions=suggestions
        )


@dataclass
class ImageFilenameAutomator:
    """
    F2/F6/F10/F14: Generates SEO-optimized image filenames.
    """
    field_id: str = "F2"
    description: str = "Generates SEO-optimized image filenames"
    automation_level: AutomationLevel = AutomationLevel.FULL
    requires_api: bool = False
    
    MAX_LENGTH = 60
    STOP_WORDS = {'a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by'}
    
    def run(self, content_context: str, original_filename: Optional[str] = None) -> AutomatorResult:
        """
        Generate slug-style filenames: lowercase, hyphens, keywords.
        Pattern: primary-keyword-secondary-keyword-[index].ext
        
        Args:
            content_context: Context text to extract keywords from
            original_filename: Original filename for extension reference
            
        Returns:
            AutomatorResult with suggested_filename, keywords_used, char_count
        """
        if not content_context:
            return AutomatorResult(
                success=False,
                data={"suggested_filename": "", "keywords_used": [], "char_count": 0},
                field_id=self.field_id,
                message="Content context is required",
                confidence=0.0
            )
        
        # Extract extension from original filename or default to .jpg
        extension = '.jpg'
        if original_filename:
            ext_match = re.search(r'\.([a-z]{3,4})$', original_filename, re.IGNORECASE)
            if ext_match:
                extension = '.' + ext_match.group(1).lower()
        
        # Extract keywords from content
        # Remove punctuation and split into words
        clean_text = re.sub(r'[^\w\s-]', ' ', content_context.lower())
        words = clean_text.split()
        
        # Filter stop words and get meaningful keywords
        keywords = []
        for word in words:
            if word not in self.STOP_WORDS and len(word) > 2:
                keywords.append(word)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_keywords = []
        for kw in keywords:
            if kw not in seen:
                seen.add(kw)
                unique_keywords.append(kw)
        
        # Build filename with keywords
        filename_parts = []
        total_len = 0
        max_keywords = 5
        
        for kw in unique_keywords[:max_keywords]:
            part_len = len(kw) + 1  # +1 for hyphen
            if total_len + part_len + len(extension) <= self.MAX_LENGTH:
                filename_parts.append(kw)
                total_len += part_len
            else:
                break
        
        if not filename_parts:
            filename_parts = ['image']
        
        suggested_filename = '-'.join(filename_parts) + extension
        
        # Final length check and truncate if needed
        if len(suggested_filename) > self.MAX_LENGTH:
            suggested_filename = suggested_filename[:self.MAX_LENGTH - len(extension)] + extension
        
        return AutomatorResult(
            success=True,
            data={
                "suggested_filename": suggested_filename,
                "keywords_used": filename_parts,
                "char_count": len(suggested_filename),
                "extension": extension
            },
            field_id=self.field_id,
            message=f"Generated filename with {len(filename_parts)} keywords",
            confidence=0.9
        )


@dataclass
class ImageAltAutomator:
    """
    F3/F7/F11/F15: Generates descriptive alt text for images.
    """
    field_id: str = "F3"
    description: str = "Generates descriptive alt text for images"
    automation_level: AutomationLevel = AutomationLevel.PARTIAL
    requires_api: bool = False
    
    MAX_LENGTH = 125
    PREFIXES_TO_AVOID = ['image of', 'picture of', 'photo of', 'photograph of', 'graphic of', 'illustration of']
    
    def run(self, image_context: str, surrounding_text: Optional[str] = None) -> AutomatorResult:
        """
        Generate 125-char max descriptive alt text.
        Include primary keyword naturally, avoid "image of" prefixes.
        
        Args:
            image_context: Description or context of the image
            surrounding_text: Optional surrounding article text for keyword extraction
            
        Returns:
            AutomatorResult with alt_text, char_count, keyword_included
        """
        if not image_context:
            return AutomatorResult(
                success=False,
                data={"alt_text": "", "char_count": 0, "keyword_included": False},
                field_id=self.field_id,
                message="Image context is required",
                confidence=0.0
            )
        
        # Extract primary keyword from surrounding text if available
        primary_keyword = None
        if surrounding_text:
            # Get first significant word from surrounding text
            words = re.findall(r'\b[a-zA-Z]{4,}\b', surrounding_text.lower())
            if words:
                primary_keyword = words[0]
        
        # Clean the image context
        alt_text = image_context.strip()
        
        # Remove prefixes to avoid
        alt_lower = alt_text.lower()
        for prefix in self.PREFIXES_TO_AVOID:
            if alt_lower.startswith(prefix):
                alt_text = alt_text[len(prefix):].strip()
                break
        
        # Capitalize first letter
        if alt_text:
            alt_text = alt_text[0].upper() + alt_text[1:]
        
        # Include primary keyword if not already present
        keyword_included = False
        if primary_keyword:
            if primary_keyword.lower() in alt_text.lower():
                keyword_included = True
            elif len(alt_text) + len(primary_keyword) + 3 <= self.MAX_LENGTH:
                # Try to append keyword naturally
                alt_text = f"{alt_text} featuring {primary_keyword}"
                keyword_included = True
        
        # Truncate to max length
        if len(alt_text) > self.MAX_LENGTH:
            alt_text = alt_text[:self.MAX_LENGTH - 3].rsplit(' ', 1)[0] + '...'
        
        # Remove any double spaces
        alt_text = re.sub(r'\s+', ' ', alt_text).strip()
        
        return AutomatorResult(
            success=True,
            data={
                "alt_text": alt_text,
                "char_count": len(alt_text),
                "keyword_included": keyword_included,
                "primary_keyword": primary_keyword
            },
            field_id=self.field_id,
            message=f"Generated alt text ({len(alt_text)} chars)",
            confidence=0.85
        )


@dataclass
class ImageCaptionAutomator:
    """
    F4/F8/F12/F16: Generates engaging image captions.
    """
    field_id: str = "F4"
    description: str = "Generates engaging image captions"
    automation_level: AutomationLevel = AutomationLevel.PARTIAL
    requires_api: bool = False
    
    MIN_LENGTH = 150
    MAX_LENGTH = 200
    CTA_PHRASES = ['learn more', 'discover', 'find out', 'see how', 'read more', 'explore']
    STATISTICS_PATTERNS = [r'\d+%', r'\$\d+', r'\d+\s*(million|billion|thousand)', r'\d+\s*(percent|increase|decrease)']
    
    def run(self, image_context: str, article_context: Optional[str] = None) -> AutomatorResult:
        """
        Generate 150-200 char captions with context.
        Can include CTA for relevant statistics.
        
        Args:
            image_context: Description or context of the image
            article_context: Optional article context for relevance
            
        Returns:
            AutomatorResult with caption, char_count, includes_cta
        """
        if not image_context:
            return AutomatorResult(
                success=False,
                data={"caption": "", "char_count": 0, "includes_cta": False},
                field_id=self.field_id,
                message="Image context is required",
                confidence=0.0
            )
        
        # Start with image context
        caption = image_context.strip()
        
        # Check for statistics in the context
        has_statistics = any(re.search(pattern, image_context, re.IGNORECASE) 
                            for pattern in self.STATISTICS_PATTERNS)
        
        # Check for statistics in article context too
        if not has_statistics and article_context:
            has_statistics = any(re.search(pattern, article_context, re.IGNORECASE) 
                                for pattern in self.STATISTICS_PATTERNS)
        
        # Build caption
        includes_cta = False
        
        if has_statistics:
            # Add CTA for statistics-related images
            cta = " Learn more about these findings."
            if len(caption) + len(cta) <= self.MAX_LENGTH:
                caption = caption.rstrip('.') + '.' + cta
                includes_cta = True
        
        # Extend caption if too short
        if len(caption) < self.MIN_LENGTH and article_context:
            # Extract relevant sentence from article context
            sentences = re.split(r'[.!?]+', article_context)
            for sentence in sentences:
                sentence = sentence.strip()
                if sentence and len(caption) + len(sentence) + 3 <= self.MAX_LENGTH:
                    caption = caption.rstrip('.') + ' - ' + sentence + '.'
                    if len(caption) >= self.MIN_LENGTH:
                        break
        
        # If still too short, that's okay - return as is
        # Truncate if too long
        if len(caption) > self.MAX_LENGTH:
            caption = caption[:self.MAX_LENGTH - 3].rsplit(' ', 1)[0] + '...'
        
        # Clean up
        caption = re.sub(r'\s+', ' ', caption).strip()
        if not caption.endswith('.') and not caption.endswith('...'):
            caption += '.'
        
        return AutomatorResult(
            success=True,
            data={
                "caption": caption,
                "char_count": len(caption),
                "includes_cta": includes_cta,
                "has_statistics": has_statistics
            },
            field_id=self.field_id,
            message=f"Generated caption ({len(caption)} chars)",
            confidence=0.8
        )


# Factory functions for different image sets
def create_image_url_automator(image_set: int = 1) -> ImageURLAutomator:
    """Create ImageURLAutomator for specific image set (1-4)."""
    field_ids = {1: "F1", 2: "F5", 3: "F9", 4: "F13"}
    return ImageURLAutomator(field_id=field_ids.get(image_set, "F1"))


def create_image_filename_automator(image_set: int = 1) -> ImageFilenameAutomator:
    """Create ImageFilenameAutomator for specific image set (1-4)."""
    field_ids = {1: "F2", 2: "F6", 3: "F10", 4: "F14"}
    return ImageFilenameAutomator(field_id=field_ids.get(image_set, "F2"))


def create_image_alt_automator(image_set: int = 1) -> ImageAltAutomator:
    """Create ImageAltAutomator for specific image set (1-4)."""
    field_ids = {1: "F3", 2: "F7", 3: "F11", 4: "F15"}
    return ImageAltAutomator(field_id=field_ids.get(image_set, "F3"))


def create_image_caption_automator(image_set: int = 1) -> ImageCaptionAutomator:
    """Create ImageCaptionAutomator for specific image set (1-4)."""
    field_ids = {1: "F4", 2: "F8", 3: "F12", 4: "F16"}
    return ImageCaptionAutomator(field_id=field_ids.get(image_set, "F4"))
