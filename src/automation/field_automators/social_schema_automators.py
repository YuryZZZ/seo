"""
Social Schema Automators (Section B extended)
OpenGraph and Twitter Cards automators for social media optimization.
"""

from typing import Dict, Optional, Any
import re
from .base_automator import BaseAutomator


class OpenGraphAutomator(BaseAutomator):
    """
    Automator for OpenGraph meta tags.
    Generates og:title, og:type, og:url, og:description, og:image fields.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """
        Generate OpenGraph meta tag values.
        
        Args:
            data: Input dict containing post_title, canonical_url, 
                  post_excerpt, post_content, seo_title
            
        Returns:
            Dict with og_title, og_type, og_url, og_description, og_image
        """
        # Title: Use seo_title if available, fallback to post_title, max 60 chars
        title = data.get('seo_title') or data.get('post_title', '')
        og_title = title[:60].strip() if title else ''
        
        # Type: Default to article for blog posts
        og_type = self._determine_og_type(data)
        
        # URL: Use canonical URL
        og_url = data.get('canonical_url', '')
        
        # Description: Use meta_description or excerpt, max 200 chars
        description = data.get('meta_description') or data.get('post_excerpt', '')
        og_description = description[:200].strip() if description else ''
        
        # Image: Extract first image from content or use featured image
        og_image = self._extract_image(data)
        
        return {
            'og_title': og_title,
            'og_type': og_type,
            'og_url': og_url,
            'og_description': og_description,
            'og_image': og_image
        }
    
    def _determine_og_type(self, data: dict) -> str:
        """Determine appropriate OpenGraph type based on content."""
        schema_type = data.get('schema_type', '')
        if schema_type == 'Product':
            return 'product'
        elif schema_type == 'Recipe':
            return 'recipe'
        elif schema_type in ['VideoObject', 'VideoObject']:
            return 'video.other'
        return 'article'
    
    def _extract_image(self, data: dict) -> str:
        """Extract primary image URL from content or featured image."""
        # Check for featured image first
        featured_image = data.get('featured_image_url', '')
        if featured_image:
            return featured_image
        
        # Extract first image from post content
        content = data.get('post_content', '')
        img_match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', content)
        if img_match:
            return img_match.group(1)
        
        return ''


class TwitterCardsAutomator(BaseAutomator):
    """
    Automator for Twitter Card meta tags.
    Generates twitter:card, twitter:title, twitter:description, twitter:image fields.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """
        Generate Twitter Card meta tag values.
        
        Args:
            data: Input dict containing post_title, post_content,
                  meta_description, post_excerpt
            
        Returns:
            Dict with twitter_card, twitter_title, twitter_description, twitter_image
        """
        # Title: Max 70 chars for Twitter
        title = data.get('seo_title') or data.get('post_title', '')
        twitter_title = title[:70].strip() if title else ''
        
        # Card type: summary_large_image if image present, else summary
        has_image = self._has_image(data)
        twitter_card = 'summary_large_image' if has_image else 'summary'
        
        # Description: Max 200 chars
        description = data.get('meta_description') or data.get('post_excerpt', '')
        twitter_description = description[:200].strip() if description else ''
        
        # Image
        twitter_image = self._extract_image(data)
        
        return {
            'twitter_card': twitter_card,
            'twitter_title': twitter_title,
            'twitter_description': twitter_description,
            'twitter_image': twitter_image
        }
    
    def _has_image(self, data: dict) -> bool:
        """Check if content has any images."""
        # Check featured image
        if data.get('featured_image_url'):
            return True
        
        # Check content for images
        content = data.get('post_content', '')
        return bool(re.search(r'<img[^>]+>', content))
    
    def _extract_image(self, data: dict) -> str:
        """Extract primary image URL."""
        featured_image = data.get('featured_image_url', '')
        if featured_image:
            return featured_image
        
        content = data.get('post_content', '')
        img_match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', content)
        if img_match:
            return img_match.group(1)
        
        return ''
