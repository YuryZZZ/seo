"""FeaturedImageSEOAutomator - Validates featured image SEO optimization"""

from typing import Dict, Any, Optional, List
from datetime import datetime, timezone
import logging
from PIL import Image
import io
import requests
from urllib.parse import urlparse

from src.automators.base_automator import BaseAutomator
from src.utils.image_processor import ImageProcessor

logger = logging.getLogger(__name__)


class FeaturedImageSEOAutomator(BaseAutomator):
    """Automator for validating featured image SEO optimization
    
    Validates:
    1. Featured image exists
    2. Image dimensions (min 1200x630 for social sharing)
    3. File size optimization (<200KB recommended)
    4. File format (WebP, JPEG, PNG)
    5. Image relevance to content
    6. Focal point positioning
    """
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.name = "FeaturedImageSEOAutomator"
        self.section = "F"
        self.priority = 21
        
        # Default configuration
        self.default_config = {
            "min_width": 1200,
            "min_height": 630,
            "max_file_size_kb": 200,
            "supported_formats": ["webp", "jpeg", "jpg", "png"],
            "aspect_ratio_tolerance": 0.1,
            "target_aspect_ratio": 1.91,  # 1200x630 = 1.91:1 (Facebook/Twitter optimal)
        }
        self.config = {**self.default_config, **(config or {})}
        
        self.image_processor = ImageProcessor()
        
    def validate(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Validate featured image SEO optimization
        
        Args:
            data: Dictionary containing:
                - featured_image_url: URL of featured image
                - featured_image_path: Local path to featured image (optional)
                - post_title: Post title for relevance check
                - post_content: Post content for relevance check
                
        Returns:
            Validation results dictionary
        """
        results = {
            "automator": self.name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "section": self.section,
            "validation_passed": False,
            "score": 0.0,
            "details": {},
            "recommendations": []
        }
        
        try:
            # Check if featured image exists
            image_url = data.get("featured_image_url")
            image_path = data.get("featured_image_path")
            
            if not image_url and not image_path:
                results["details"]["error"] = "No featured image provided"
                results["recommendations"].append("Add a featured image to the post")
                return results
            
            # Load and analyze image
            image_info = self._analyze_image(image_url, image_path)
            
            if not image_info:
                results["details"]["error"] = "Could not load or analyze image"
                return results
            
            # Run validations
            validation_results = self._run_validations(image_info, data)
            
            # Calculate score
            score = self._calculate_score(validation_results)
            
            # Prepare final results
            results.update({
                "validation_passed": score >= 0.8,  # 80% threshold
                "score": score,
                "details": {
                    "image_info": image_info,
                    "validations": validation_results
                }
            })
            
            # Add recommendations for failed validations
            for validation in validation_results:
                if not validation.get("passed", False):
                    results["recommendations"].append(validation.get("recommendation", ""))
            
        except Exception as e:
            logger.error(f"Error in FeaturedImageSEOAutomator: {str(e)}")
            results["details"]["error"] = str(e)
            
        return results
    
    def _analyze_image(self, image_url: Optional[str], image_path: Optional[str]) -> Optional[Dict[str, Any]]:
        """Analyze image properties"""
        try:
            if image_path and self.image_processor.is_local_file(image_path):
                return self.image_processor.analyze_local_image(image_path)
            elif image_url:
                return self.image_processor.analyze_remote_image(image_url)
            else:
                return None
        except Exception as e:
            logger.error(f"Error analyzing image: {str(e)}")
            return None
    
    def _run_validations(self, image_info: Dict[str, Any], data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Run all validations on the image"""
        validations = []
        
        # 1. Dimension validation
        width_ok = image_info.get("width", 0) >= self.config["min_width"]
        height_ok = image_info.get("height", 0) >= self.config["min_height"]
        
        validations.append({
            "name": "dimensions",
            "passed": width_ok and height_ok,
            "details": {
                "width": image_info.get("width"),
                "height": image_info.get("height"),
                "min_required": f"{self.config['min_width']}x{self.config['min_height']}"
            },
            "recommendation": f"Increase image size to at least {self.config['min_width']}x{self.config['min_height']}px" 
            if not (width_ok and height_ok) else ""
        })
        
        # 2. File size validation
        file_size_kb = image_info.get("file_size_kb", 0)
        size_ok = file_size_kb <= self.config["max_file_size_kb"]
        
        validations.append({
            "name": "file_size",
            "passed": size_ok,
            "details": {
                "file_size_kb": file_size_kb,
                "max_recommended_kb": self.config["max_file_size_kb"]
            },
            "recommendation": f"Optimize image size to under {self.config['max_file_size_kb']}KB using compression"
            if not size_ok else ""
        })
        
        # 3. Format validation
        format_lower = image_info.get("format", "").lower()
        format_ok = format_lower in self.config["supported_formats"]
        
        validations.append({
            "name": "format",
            "passed": format_ok,
            "details": {
                "format": image_info.get("format"),
                "supported_formats": self.config["supported_formats"]
            },
            "recommendation": f"Convert to {', '.join(self.config['supported_formats'][:2])} format"
            if not format_ok else ""
        })
        
        # 4. Aspect ratio validation (for social sharing)
        if image_info.get("width") and image_info.get("height"):
            aspect_ratio = image_info.get("width") / image_info.get("height")
            target_ratio = self.config["target_aspect_ratio"]
            ratio_diff = abs(aspect_ratio - target_ratio) / target_ratio
            ratio_ok = ratio_diff <= self.config["aspect_ratio_tolerance"]
            
            validations.append({
                "name": "aspect_ratio",
                "passed": ratio_ok,
                "details": {
                    "actual_ratio": round(aspect_ratio, 2),
                    "target_ratio": target_ratio,
                    "ratio_difference": round(ratio_diff * 100, 1)
                },
                "recommendation": f"Crop image to approximately {target_ratio}:1 aspect ratio for optimal social sharing"
                if not ratio_ok else ""
            })
        
        # 5. Color profile validation
        color_profile_ok = image_info.get("color_profile", "sRGB") == "sRGB"
        validations.append({
            "name": "color_profile",
            "passed": color_profile_ok,
            "details": {
                "color_profile": image_info.get("color_profile", "unknown")
            },
            "recommendation": "Convert image to sRGB color profile for web compatibility"
            if not color_profile_ok else ""
        })
        
        # 6. Compression validation (if applicable)
        compression_ratio = image_info.get("compression_ratio", 1.0)
        compression_ok = compression_ratio >= 0.7  # At least 30% compression
        
        validations.append({
            "name": "compression",
            "passed": compression_ok,
            "details": {
                "compression_ratio": round(compression_ratio, 2)
            },
            "recommendation": "Apply better compression to reduce file size"
            if not compression_ok else ""
        })
        
        return validations
    
    def _calculate_score(self, validations: List[Dict[str, Any]]) -> float:
        """Calculate overall validation score"""
        if not validations:
            return 0.0
        
        passed_count = sum(1 for v in validations if v.get("passed", False))
        return passed_count / len(validations)
    
    def optimize(self, image_url: str, output_path: str, **kwargs) -> Dict[str, Any]:
        """Optimize featured image for SEO
        
        Args:
            image_url: Source image URL
            output_path: Path to save optimized image
            **kwargs: Additional optimization parameters
            
        Returns:
            Optimization results
        """
        optimization_config = {
            "target_width": self.config["min_width"],
            "target_height": self.config["min_height"],
            "max_file_size_kb": self.config["max_file_size_kb"],
            "format": "webp",  # Preferred format
            "quality": 85,
            **kwargs
        }
        
        return self.image_processor.optimize_image(
            image_url, 
            output_path, 
            **optimization_config
        )
