"""
Image SEO Research Module
Research on Google Discover, WebP optimization, and image search for 2025-2026.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class ImageSEOMetrics:
    """Image SEO performance metrics"""
    discover_eligible: bool
    webp_format: bool
    alt_text_length: int
    file_size_kb: float
    dimensions: tuple

class ImageSEOResearcher:
    """
    Research module for Image SEO optimization.
    
    Key Statistics (2025):
    - Google Discover requires 1200px minimum width
    - WebP 25-35% smaller than JPEG
    - Alt text max 125 characters
    - Pinterest alt text = +123% outbound clicks
    - Google Lens grew 10x (1M → 10M visits)
    - 97% browser support for WebP
    """
    
    # Platform requirements
    DISCOVER_MIN_WIDTH = 1200
    DISCOVER_RECOMMENDED = (1200, 630)
    PINTEREST_IDEAL = (1000, 1500)  # 2:3 ratio
    
    # Format compression
    FORMAT_SAVINGS = {
        'webp_vs_jpeg': 0.30,  # 30% smaller
        'webp_vs_png': 0.26,
        'avif_vs_jpeg': 0.50   # 50% smaller
    }
    
    def calculate_image_seo_score(self, image_data: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate comprehensive Image SEO score"""
        score = 0.0
        factors = {}
        
        # Format check
        fmt = image_data.get('format', '').lower()
        if fmt == 'avif':
            score += 20.0
            factors['format'] = 'avif'
        elif fmt == 'webp':
            score += 15.0
            factors['format'] = 'webp'
        elif fmt in ['jpg', 'jpeg', 'png']:
            score += 5.0
            factors['format'] = fmt
        
        # Alt text
        alt = image_data.get('alt_text', '')
        if 50 <= len(alt) <= 125:
            score += 20.0
        elif len(alt) > 0:
            score += 10.0
        factors['alt_text_length'] = len(alt)
        
        # Discover eligibility
        width = image_data.get('width', 0)
        if width >= 1200:
            score += 15.0
            factors['discover_eligible'] = True
        
        # File size optimization
        size_kb = image_data.get('file_size_kb', 9999)
        if size_kb <= 100:
            score += 15.0
        elif size_kb <= 200:
            score += 10.0
        factors['file_size_kb'] = size_kb
        
        # Schema markup
        if image_data.get('has_image_schema'):
            score += 15.0
            factors['schema'] = True
        
        # Descriptive filename
        filename = image_data.get('filename', '')
        if self._is_descriptive_filename(filename):
            score += 15.0
            factors['descriptive_filename'] = True
        
        return {
            'image_seo_score': min(100.0, score),
            'factors': factors,
            'discover_eligible': width >= 1200,
            'pinterest_optimized': self._check_pinterest_optimized(image_data)
        }
    
    def _is_descriptive_filename(self, filename: str) -> bool:
        """Check if filename is SEO-optimized"""
        # Remove extension
        name = filename.rsplit('.', 1)[0].lower()
        
        # Check for bad patterns
        bad_patterns = ['img_', 'dsc_', 'image', 'photo', 'screenshot']
        for pattern in bad_patterns:
            if name.startswith(pattern):
                return False
        
        # Check for good patterns (hyphenated words)
        if '-' in name and len(name) > 10:
            return True
        
        return False
    
    def _check_pinterest_optimized(self, image_data: Dict) -> bool:
        """Check if image is optimized for Pinterest"""
        width = image_data.get('width', 0)
        height = image_data.get('height', 0)
        
        if width == 0 or height == 0:
            return False
        
        # Check 2:3 ratio (1000x1500)
        ratio = height / width
        return 1.4 <= ratio <= 1.6
    
    def get_discover_meta_tag(self) -> str:
        """Get required meta tag for Google Discover"""
        return '<meta name="robots" content="max-image-preview:large">'
    
    def get_alt_text_guidelines(self) -> List[str]:
        """Get alt text best practices"""
        return [
            "Maximum 125 characters",
            "Be descriptive and specific",
            "Include keywords naturally",
            "Don't start with 'image of' or 'picture of'",
            "Describe function for buttons/links",
            "Leave empty for decorative images only"
        ]
    
    def get_filename_convention(self) -> Dict[str, List[str]]:
        """Get filename do's and don'ts"""
        return {
            'do': [
                "Use hyphens to separate words",
                "Use lowercase letters only",
                "Be descriptive (2-5 words)",
                "Include keywords naturally",
                "Keep under 100 characters"
            ],
            'dont': [
                "Use spaces or underscores",
                "Use generic names (IMG_1234.jpg)",
                "Keyword stuff",
                "Use special characters",
                "Exceed 100 characters"
            ],
            'examples': {
                'good': [
                    "organic-gardening-tools-raised-bed.webp",
                    "black-leather-chelsea-boot-side-view.webp"
                ],
                'bad': [
                    "IMG_1234.jpg",
                    "image1.png",
                    "buy_shoes_cheap_running_discount.jpg"
                ]
            }
        }
    
    def get_responsive_image_template(self) -> str:
        """Get responsive image HTML template"""
        return '''<picture>
  <source srcset="image.avif" type="image/avif">
  <source srcset="image.webp" type="image/webp">
  <img src="image.jpg" 
       alt="Descriptive alt text here" 
       loading="lazy"
       width="800" 
       height="600">
</picture>'''
