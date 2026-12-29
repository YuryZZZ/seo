"""
Media Automators
Image alt text, optimization, and video SEO automators.
"""
from typing import Dict, List, Optional
import re
from .base_automator import BaseAutomator


class ImageAltTextAutomator(BaseAutomator):
    """Automator for image alt text analysis and optimization."""
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """Analyze image alt text coverage in content."""
        images = re.findall(r'<img[^>]+>', data.get('post_content', ''))
        total_images = len(images)
        images_with_alt = sum(1 for img in images if 'alt=' in img)
        alt_coverage = images_with_alt / max(total_images, 1)
        
        return {
            'image_count': total_images,
            'alt_text_coverage': alt_coverage,
            'images_missing_alt': total_images - images_with_alt
        }


class ImageOptimizationAutomator(BaseAutomator):
    """Automator for image format and lazy loading optimization."""
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """Check image optimization status in content."""
        content = data.get('post_content', '')
        
        return {
            'has_webp': '.webp' in content,
            'lazy_load_ready': 'loading="lazy"' in content,
            'has_srcset': 'srcset=' in content
        }


class VideoSEOAutomator(BaseAutomator):
    """Automator for video SEO analysis."""
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """Analyze video SEO elements in content."""
        content = data.get('post_content', '')
        videos = len(re.findall(r'<(?:video|iframe)[^>]*>', content))
        
        return {
            'video_count': videos,
            'has_transcript': 'transcript' in content.lower(),
            'has_schema_video': 'VideoObject' in content
        }
