"""Media automators for Section P - Image, Video, and Media Optimization."""
from typing import Dict, Any, List, Optional
from ..base_automator import BaseAutomator
import re


class PartImageAutomator(BaseAutomator):
    """Generates SEO-optimized image recommendations."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "part_image"
        self.section = "P"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Part image must be a dictionary")
            return result
            
        required = ["url", "alt_text"]
        for key in required:
            if key not in value:
                result["errors"].append(f"Missing '{key}'")
                result["valid"] = False
                
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        
        # Generate image recommendation
        filename = f"{focus_keyword or title}".lower().replace(" ", "-")
        filename = re.sub(r'[^\w\-]', '', filename)
        
        return {
            "url": f"/images/{filename}.webp",
            "alt_text": f"{focus_keyword or title} - comprehensive guide",
            "title": title,
            "caption": f"Visual guide to {focus_keyword or title}",
            "dimensions": {
                "width": 1200,
                "height": 630
            },
            "format": "webp",
            "optimization": "compressed, lazy-loaded"
        }
        
    def get_failure_mode(self) -> str:
        return "use_placeholder"


class PartVideoAutomator(BaseAutomator):
    """Video content recommendations and optimization."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "part_video"
        self.section = "P"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Video data must be a dictionary")
            return result
            
        if "url" not in value and "embed_code" not in value:
            result["warnings"].append("Video missing url or embed_code")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        
        return {
            "platform": "youtube",
            "url": "",
            "title": f"{title} - Video Tutorial",
            "description": f"Learn about {focus_keyword or title} in this comprehensive video guide.",
            "duration_recommended": "5-10 minutes",
            "has_transcript": False,
            "has_captions": False,
            "thumbnail_url": "",
            "optimization_tips": [
                "Add closed captions for accessibility",
                "Include transcript below video",
                "Optimize thumbnail for clicks",
                "Add video schema markup"
            ]
        }
        
    def get_failure_mode(self) -> str:
        return "skip_video"


class MediaOptimizationAutomator(BaseAutomator):
    """Overall media optimization score."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "media_optimization_score"
        self.section = "P"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Media optimization must be a dictionary")
            return result
            
        if "score" not in value:
            result["errors"].append("Missing 'score'")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        content = context.get("post_content", "")
        
        score = 0
        checks = {}
        
        # Check for images
        has_images = "<img" in content.lower() or "![" in content
        checks["has_images"] = has_images
        if has_images:
            score += 25
            
        # Check for alt text
        has_alt = 'alt="' in content.lower() or "alt='" in content.lower()
        checks["has_alt_text"] = has_alt
        if has_alt:
            score += 25
            
        # Check for video
        has_video = "youtube" in content.lower() or "vimeo" in content.lower() or "<video" in content.lower()
        checks["has_video"] = has_video
        if has_video:
            score += 15
            
        # Check for schema
        has_schema = "schema.org" in content.lower() or "json-ld" in content.lower()
        checks["has_schema"] = has_schema
        if has_schema:
            score += 20
            
        # Check for lazy loading
        has_lazy = "loading=" in content.lower() or "lazy" in content.lower()
        checks["has_lazy_loading"] = has_lazy
        if has_lazy:
            score += 15
            
        return {
            "score": score,
            "status": "excellent" if score >= 80 else "good" if score >= 60 else "needs_improvement",
            "checks": checks,
            "recommendations": self._get_recommendations(checks)
        }
        
    def _get_recommendations(self, checks: Dict) -> List[str]:
        recs = []
        if not checks.get("has_images"):
            recs.append("Add relevant images to content")
        if not checks.get("has_alt_text"):
            recs.append("Add descriptive alt text to all images")
        if not checks.get("has_lazy_loading"):
            recs.append("Implement lazy loading for images")
        if not checks.get("has_schema"):
            recs.append("Add ImageObject/VideoObject schema")
        return recs
        
    def get_failure_mode(self) -> str:
        return "use_zero_score"


class ImageAltTextAutomator(BaseAutomator):
    """Generates descriptive alt text (max 125 chars)."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "image_alt_text"
        self.section = "P"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Alt text must be a non-empty string")
            return result
            
        if len(value) > 125:
            result["warnings"].append(f"Alt text too long ({len(value)} chars, max 125)")
            
        if value.lower().startswith("image of") or value.lower().startswith("picture of"):
            result["warnings"].append("Alt text should not start with 'image of' or 'picture of'")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        image_context = context.get("image_context", "")
        
        # Generate descriptive alt text
        if image_context:
            alt = f"{image_context} - {focus_keyword}" if focus_keyword else image_context
        elif focus_keyword:
            alt = f"{focus_keyword} diagram showing key concepts related to {title}"
        else:
            alt = f"Visual illustration of {title}"
            
        # Truncate to 125 chars
        if len(alt) > 125:
            alt = alt[:122] + "..."
            
        return alt
        
    def get_failure_mode(self) -> str:
        return "use_title"


class ImageFilenameAutomator(BaseAutomator):
    """Generates SEO-friendly filenames (hyphenated)."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "image_filename"
        self.section = "P"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Filename must be a non-empty string")
            return result
            
        # Check for SEO-friendly format
        if " " in value:
            result["warnings"].append("Filename contains spaces (use hyphens)")
        if re.search(r'[A-Z]', value):
            result["warnings"].append("Filename contains uppercase (use lowercase)")
        if re.search(r'[^a-z0-9\-\.]', value):
            result["warnings"].append("Filename contains special characters")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        image_type = context.get("image_type", "main")
        
        # Create base from focus keyword or title
        base = focus_keyword or title
        
        # Convert to SEO-friendly format
        filename = base.lower()
        filename = re.sub(r'[^\w\s]', '', filename)
        filename = re.sub(r'\s+', '-', filename)
        filename = re.sub(r'-+', '-', filename)
        
        # Add type suffix
        if image_type != "main":
            filename = f"{filename}-{image_type}"
            
        # Add extension
        filename = f"{filename}.webp"
        
        return filename
        
    def get_failure_mode(self) -> str:
        return "use_generic"


class ImageCaptionAutomator(BaseAutomator):
    """Generates informative image captions."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "image_caption"
        self.section = "P"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Caption must be a string")
            return result
            
        if value and len(value) < 10:
            result["warnings"].append("Caption may be too short")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        
        return f"Figure: {focus_keyword or title} - Key concepts and implementation details visualized."
        
    def get_failure_mode(self) -> str:
        return "use_empty"


class VideoThumbnailAutomator(BaseAutomator):
    """Recommends video thumbnail best practices."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "video_thumbnail"
        self.section = "P"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Thumbnail data must be a dictionary")
            return result
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        title = context.get("post_title", "")
        
        return {
            "recommended_size": "1280x720",
            "format": "jpg or png",
            "best_practices": [
                "Include face or human element for 30% higher CTR",
                "Use contrasting colors",
                "Add text overlay (max 3 words)",
                "Show emotion or action",
                "Ensure readability at small sizes"
            ],
            "title_overlay": title[:50],
            "has_face": False,
            "text_overlay_recommended": True
        }
        
    def get_failure_mode(self) -> str:
        return "use_defaults"


class VideoTranscriptAutomator(BaseAutomator):
    """Checks for video transcripts."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "video_transcript"
        self.section = "P"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Transcript must be a string")
            return result
            
        if not value:
            result["warnings"].append("No transcript provided - required for accessibility")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "has_transcript": False,
            "transcript_text": "",
            "word_count": 0,
            "recommendation": "Add full transcript for accessibility and SEO",
            "benefits": [
                "Improved accessibility (WCAG compliance)",
                "Better SEO (indexable content)",
                "Higher engagement (users can scan)",
                "Repurpose content (blog posts, quotes)"
            ]
        }
        
    def get_failure_mode(self) -> str:
        return "mark_missing"


class ImageDimensionsAutomator(BaseAutomator):
    """Validates image dimensions (>=1200px for Discover)."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "image_dimensions"
        self.section = "P"
        self.MIN_WIDTH_DISCOVER = 1200
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Dimensions must be a dictionary")
            return result
            
        width = value.get("width", 0)
        height = value.get("height", 0)
        
        if width < self.MIN_WIDTH_DISCOVER:
            result["warnings"].append(f"Width {width}px < {self.MIN_WIDTH_DISCOVER}px (Google Discover requirement)")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        use_case = context.get("image_use_case", "featured")
        
        dimensions = {
            "featured": {"width": 1200, "height": 630, "aspect_ratio": "1.91:1"},
            "content": {"width": 800, "height": 450, "aspect_ratio": "16:9"},
            "social": {"width": 1200, "height": 628, "aspect_ratio": "1.91:1"},
            "thumbnail": {"width": 300, "height": 200, "aspect_ratio": "3:2"},
            "discover": {"width": 1200, "height": 800, "aspect_ratio": "3:2"}
        }
        
        return dimensions.get(use_case, dimensions["featured"])
        
    def get_failure_mode(self) -> str:
        return "use_featured"


class ImageFormatAutomator(BaseAutomator):
    """Recommends WebP format."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "image_format"
        self.section = "P"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        valid_formats = ["webp", "avif", "jpg", "jpeg", "png", "gif"]
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("Format must be a string")
            return result
            
        if value.lower() not in valid_formats:
            result["errors"].append(f"Invalid format '{value}'")
            result["valid"] = False
            
        if value.lower() in ["png", "gif"]:
            result["warnings"].append("Consider WebP for better compression")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "recommended": "webp",
            "fallback": "jpg",
            "modern_format": "avif",
            "reasons": [
                "WebP: 25-35% smaller than JPEG",
                "WebP: Supports transparency",
                "WebP: 97% browser support",
                "AVIF: 50% smaller (limited support)"
            ],
            "content_type_recommendation": {
                "photographs": "webp",
                "screenshots": "webp or png",
                "logos": "svg or webp",
                "animations": "webp or gif"
            }
        }
        
    def get_failure_mode(self) -> str:
        return "use_jpeg"


class VideoLengthAutomator(BaseAutomator):
    """Optimal video length recommendations."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "video_length"
        self.section = "P"
        
    def validate(self, value: int, context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, int) or value < 0:
            result["valid"] = False
            result["errors"].append("Video length must be a positive integer (seconds)")
            return result
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        content_type = context.get("schema_type", "Article")
        
        recommendations = {
            "tutorial": {"min": 180, "max": 600, "optimal": 300, "note": "3-10 minutes for tutorials"},
            "explainer": {"min": 60, "max": 180, "optimal": 120, "note": "1-3 minutes for explainers"},
            "review": {"min": 120, "max": 420, "optimal": 240, "note": "2-7 minutes for reviews"},
            "default": {"min": 60, "max": 600, "optimal": 180, "note": "1-10 minutes optimal"}
        }
        
        rec = recommendations.get(content_type.lower(), recommendations["default"])
        rec["retention_tip"] = "Videos under 2 minutes have 70% retention"
        rec["seo_tip"] = "Longer videos (8+ min) rank better on YouTube"
        
        return rec
        
    def get_failure_mode(self) -> str:
        return "use_defaults"


class ImageCompressionAutomator(BaseAutomator):
    """Checks image file size optimization."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "image_compression"
        self.section = "P"
        self.MAX_SIZE_KB = 200
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Compression data must be a dictionary")
            return result
            
        size_kb = value.get("size_kb", 0)
        
        if size_kb > self.MAX_SIZE_KB:
            result["warnings"].append(f"Image size {size_kb}KB > {self.MAX_SIZE_KB}KB recommended")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "max_size_kb": self.MAX_SIZE_KB,
            "recommended_tools": [
                "TinyPNG",
                "ImageOptim",
                "Squoosh",
                "Sharp (Node.js)"
            ],
            "compression_levels": {
                "lossless": "No quality loss, 10-20% reduction",
                "lossy": "Slight quality loss, 40-60% reduction",
                "recommended": "Lossy 80% quality"
            },
            "lazy_loading": True,
            "responsive_images": True,
            "cdn_recommendation": "Use CDN for image delivery"
        }
        
    def get_failure_mode(self) -> str:
        return "use_defaults"


class MediaSchemaAutomator(BaseAutomator):
    """Generates ImageObject/VideoObject schema."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "media_schema"
        self.section = "P"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Schema must be a dictionary")
            return result
            
        if "@type" not in value:
            result["errors"].append("Schema missing @type")
            result["valid"] = False
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        title = context.get("post_title", "")
        url = context.get("canonical_url", "")
        
        image_schema = {
            "@context": "https://schema.org",
            "@type": "ImageObject",
            "name": title,
            "description": f"Image for {title}",
            "contentUrl": f"{url}/images/featured.webp",
            "width": 1200,
            "height": 630,
            "encodingFormat": "image/webp"
        }
        
        video_schema = {
            "@context": "https://schema.org",
            "@type": "VideoObject",
            "name": title,
            "description": f"Video tutorial for {title}",
            "thumbnailUrl": f"{url}/images/video-thumbnail.jpg",
            "uploadDate": "2026-01-01",
            "duration": "PT5M",
            "contentUrl": "",
            "embedUrl": ""
        }
        
        return {
            "image": image_schema,
            "video": video_schema,
            "usage": "Add to JSON-LD script tag in page head"
        }
        
    def get_failure_mode(self) -> str:
        return "skip_schema"


class SocialImageAutomator(BaseAutomator):
    """Open Graph/Twitter card image optimization."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "social_image"
        self.section = "P"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Social image data must be a dictionary")
            return result
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        title = context.get("post_title", "")
        url = context.get("canonical_url", "")
        
        return {
            "open_graph": {
                "og:image": f"{url}/images/og-image.jpg",
                "og:image:width": 1200,
                "og:image:height": 630,
                "og:image:alt": title
            },
            "twitter": {
                "twitter:card": "summary_large_image",
                "twitter:image": f"{url}/images/twitter-image.jpg",
                "twitter:image:alt": title
            },
            "recommended_sizes": {
                "facebook": "1200x630",
                "twitter_large": "1200x628",
                "twitter_small": "300x157",
                "linkedin": "1200x627"
            },
            "best_practices": [
                "Use same image for OG and Twitter",
                "Include brand logo in corner",
                "Test with Facebook Sharing Debugger",
                "Test with Twitter Card Validator"
            ]
        }
        
    def get_failure_mode(self) -> str:
        return "use_featured"


class InfographicAutomator(BaseAutomator):
    """Infographic content recommendations."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "infographic"
        self.section = "P"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Infographic data must be a dictionary")
            return result
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        
        return {
            "recommended": True,
            "title": f"{title} - Infographic",
            "dimensions": {
                "width": 800,
                "height": 2000,
                "format": "Long vertical (Pinterest-friendly)"
            },
            "elements": [
                "Clear headline with keyword",
                "Data visualizations (charts, graphs)",
                "Icons and illustrations",
                "Color-coded sections",
                "Source citations",
                "Brand logo",
                "Social sharing buttons"
            ],
            "seo_benefits": [
                "High shareability (backlinks)",
                "Pinterest optimization",
                "Visual content for featured snippets",
                "Increased time on page"
            ],
            "file_format": "PNG or WebP",
            "alt_text": f"Infographic: {focus_keyword or title} - visual guide with key statistics and insights"
        }
        
    def get_failure_mode(self) -> str:
        return "skip_infographic"
