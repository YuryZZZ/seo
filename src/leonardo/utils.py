"""
Leonardo AI SDK Utilities.

Helper functions for image processing, SEO optimization, and common tasks.
"""

import hashlib
import re
import base64
from typing import Optional, Dict, Any, List, Tuple
from pathlib import Path
from urllib.parse import urlparse
import logging

logger = logging.getLogger(__name__)


def generate_seo_filename(
    title: str,
    focus_keyword: str,
    extension: str = "webp",
    max_length: int = 60
) -> str:
    """
    Generate an SEO-friendly filename from title and keyword.
    
    Args:
        title: The content title
        focus_keyword: Primary SEO keyword
        extension: File extension (default: webp)
        max_length: Maximum filename length
        
    Returns:
        SEO-optimized filename
    """
    # Combine keyword and title, prioritize keyword
    combined = f"{focus_keyword}-{title}"
    
    # Convert to lowercase and replace spaces with hyphens
    slug = combined.lower().strip()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[\s_]+', '-', slug)
    slug = re.sub(r'-+', '-', slug).strip('-')
    
    # Truncate to max length
    if len(slug) > max_length:
        slug = slug[:max_length].rsplit('-', 1)[0]
    
    return f"{slug}.{extension}"


def generate_alt_text(
    title: str,
    focus_keyword: str,
    image_description: Optional[str] = None,
    max_length: int = 125
) -> str:
    """
    Generate SEO-optimized alt text for an image.
    
    Args:
        title: Content title
        focus_keyword: Primary SEO keyword
        image_description: Optional specific image description
        max_length: Maximum alt text length (screen readers cut off at ~125)
        
    Returns:
        Optimized alt text string
    """
    if image_description:
        alt_text = f"{image_description} - {title}"
    else:
        alt_text = f"{title} - {focus_keyword} illustration"
    
    # Truncate with ellipsis if needed
    if len(alt_text) > max_length:
        alt_text = alt_text[:max_length - 3] + "..."
    
    return alt_text


def build_image_prompt(
    base_subject: str,
    style: str = "professional photography",
    mood: Optional[str] = None,
    composition: Optional[str] = None,
    lighting: Optional[str] = None,
    color_palette: Optional[List[str]] = None,
    avoid_elements: Optional[List[str]] = None,
    aspect_description: Optional[str] = None
) -> Tuple[str, str]:
    """
    Build optimized prompt and negative prompt for Leonardo AI.
    
    Args:
        base_subject: Main subject of the image
        style: Artistic style (default: professional photography)
        mood: Desired mood/atmosphere
        composition: Composition guidelines
        lighting: Lighting preferences
        color_palette: List of color preferences
        avoid_elements: Elements to avoid (added to negative prompt)
        aspect_description: Additional aspect-specific details
        
    Returns:
        Tuple of (prompt, negative_prompt)
    """
    # Build positive prompt
    prompt_parts = [base_subject, style]
    
    if mood:
        prompt_parts.append(mood)
    if composition:
        prompt_parts.append(composition)
    if lighting:
        prompt_parts.append(lighting)
    if aspect_description:
        prompt_parts.append(aspect_description)
    if color_palette:
        colors = ", ".join(color_palette[:3])  # Limit to 3 colors
        prompt_parts.append(f"color palette featuring {colors}")
    
    # Add quality boosters
    quality_terms = [
        "highly detailed",
        "8k resolution",
        "professional quality",
        "sharp focus"
    ]
    prompt_parts.extend(quality_terms)
    
    prompt = ", ".join(prompt_parts)
    
    # Build negative prompt
    negative_base = [
        "blurry",
        "low quality",
        "distorted",
        "deformed",
        "watermark",
        "text overlay",
        "logo",
        "signature",
        "bad anatomy",
        "cropped",
        "out of frame",
        "pixelated",
        "jpeg artifacts"
    ]
    
    if avoid_elements:
        negative_base.extend(avoid_elements)
    
    negative_prompt = ", ".join(negative_base)
    
    return prompt, negative_prompt


def calculate_aspect_ratio(width: int, height: int) -> str:
    """
    Calculate aspect ratio string from dimensions.
    
    Args:
        width: Image width
        height: Image height
        
    Returns:
        Aspect ratio string (e.g., "16:9", "4:3", "1:1")
    """
    from math import gcd
    
    divisor = gcd(width, height)
    ratio_w = width // divisor
    ratio_h = height // divisor
    
    # Simplify common ratios
    common_ratios = {
        (16, 9): "16:9",
        (4, 3): "4:3",
        (3, 2): "3:2",
        (1, 1): "1:1",
        (2, 3): "2:3",
        (3, 4): "3:4",
        (9, 16): "9:16",
    }
    
    return common_ratios.get((ratio_w, ratio_h), f"{ratio_w}:{ratio_h}")


def get_dimensions_for_ratio(
    aspect_ratio: str,
    base_size: int = 1024
) -> Tuple[int, int]:
    """
    Get recommended dimensions for a given aspect ratio.
    
    Args:
        aspect_ratio: Desired aspect ratio (e.g., "16:9", "4:3")
        base_size: Base size for the larger dimension
        
    Returns:
        Tuple of (width, height)
    """
    ratios = {
        "16:9": (base_size, int(base_size * 9 / 16)),
        "9:16": (int(base_size * 9 / 16), base_size),
        "4:3": (base_size, int(base_size * 3 / 4)),
        "3:4": (int(base_size * 3 / 4), base_size),
        "3:2": (base_size, int(base_size * 2 / 3)),
        "2:3": (int(base_size * 2 / 3), base_size),
        "1:1": (base_size, base_size),
    }
    
    if aspect_ratio in ratios:
        return ratios[aspect_ratio]
    
    # Parse custom ratio
    try:
        w, h = map(int, aspect_ratio.split(":"))
        if w >= h:
            return (base_size, int(base_size * h / w))
        else:
            return (int(base_size * w / h), base_size)
    except (ValueError, ZeroDivisionError):
        logger.warning(f"Invalid aspect ratio '{aspect_ratio}', defaulting to 1:1")
        return (base_size, base_size)


def image_to_base64(image_path: str) -> str:
    """
    Convert an image file to base64 string.
    
    Args:
        image_path: Path to the image file
        
    Returns:
        Base64 encoded image string
    """
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def base64_to_image(base64_string: str, output_path: str) -> str:
    """
    Save a base64 encoded image to file.
    
    Args:
        base64_string: Base64 encoded image
        output_path: Path to save the image
        
    Returns:
        Path to the saved image
    """
    # Remove data URL prefix if present
    if "," in base64_string:
        base64_string = base64_string.split(",", 1)[1]
    
    image_data = base64.b64decode(base64_string)
    
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(image_data)
    
    return output_path


def _safe_urlparse(url: Any):
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
        _ = parsed.port
        return parsed
    except ValueError:
        return None


def generate_image_id(url: str) -> str:
    """
    Extract or generate an image ID from a Leonardo URL.
    
    Args:
        url: Leonardo AI image URL
        
    Returns:
        Image ID string
    """
    # Try to extract ID from URL path
    parsed = _safe_urlparse(url)
    if parsed is not None:
        path_parts = parsed.path.split("/")
        for part in reversed(path_parts):
            if part and len(part) > 20:  # Leonardo IDs are typically long
                return part.split(".")[0]  # Remove extension if present

    # Generate hash from URL as fallback
    raw = "" if url is None else str(url)
    return hashlib.md5(raw.encode("utf-8", errors="replace")).hexdigest()[:24]


def validate_dimensions(width: int, height: int, min_size: int = 32, max_size: int = 2048) -> bool:
    """
    Validate image dimensions are within Leonardo's limits.
    
    Args:
        width: Image width
        height: Image height
        min_size: Minimum allowed dimension
        max_size: Maximum allowed dimension
        
    Returns:
        True if dimensions are valid
    """
    return (
        min_size <= width <= max_size and
        min_size <= height <= max_size
    )


def calculate_token_cost(
    num_images: int,
    width: int,
    height: int,
    steps: int,
    alchemy: bool = False,
    ultra: bool = False
) -> int:
    """
    Estimate token cost for a generation request.
    
    Note: This is an approximation. Actual costs may vary.
    
    Args:
        num_images: Number of images to generate
        width: Image width
        height: Image height
        steps: Number of inference steps
        alchemy: Whether alchemy is enabled
        ultra: Whether ultra mode is enabled
        
    Returns:
        Estimated token cost
    """
    # Base cost calculation
    pixel_count = width * height
    base_cost = (pixel_count / 262144) * steps  # Normalized to 512x512
    
    # Apply multipliers
    cost = base_cost * num_images
    
    if alchemy:
        cost *= 1.5
    if ultra:
        cost *= 2.0
    
    return int(cost)


class ImageBatchProcessor:
    """
    Helper class for processing batches of generated images.
    """
    
    def __init__(self, output_dir: str):
        """
        Initialize batch processor.
        
        Args:
            output_dir: Directory to save processed images
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.processed: List[Dict[str, Any]] = []
    
    def add_image(
        self,
        image_url: str,
        filename: str,
        alt_text: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Add an image to the batch for processing.
        
        Args:
            image_url: URL of the generated image
            filename: Desired filename
            alt_text: Alt text for the image
            metadata: Additional metadata
            
        Returns:
            Image info dictionary
        """
        image_info = {
            "url": image_url,
            "filename": filename,
            "alt_text": alt_text,
            "local_path": str(self.output_dir / filename),
            "metadata": metadata or {},
        }
        self.processed.append(image_info)
        return image_info
    
    def get_manifest(self) -> Dict[str, Any]:
        """
        Get a manifest of all processed images.
        
        Returns:
            Manifest dictionary
        """
        return {
            "output_dir": str(self.output_dir),
            "total_images": len(self.processed),
            "images": self.processed,
        }
    
    def generate_wordpress_import(self) -> List[Dict[str, Any]]:
        """
        Generate WordPress-compatible import data.
        
        Returns:
            List of WordPress post attachment data
        """
        wp_import = []
        for img in self.processed:
            wp_import.append({
                "type": "attachment",
                "attachment_url": img["url"],
                "title": img["filename"].rsplit(".", 1)[0],
                "alt_text": img["alt_text"],
                "meta": img.get("metadata", {}),
            })
        return wp_import
